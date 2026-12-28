"""Der Hub: haelt Collectoren, Scene State und die WebSocket-Clients zusammen.

Bewusst entkoppelte Takte:
  - ein Poll-Loop pro Quelle (3-15 s)  -> nur hier entsteht Last auf deinen APIs
  - Broadcast-Loop  pusht (2 s)        -> unabhaengig von der Client-Anzahl

Schaut niemand zu, wechselt der Hub in den Ruhebetrieb: jede Quelle wird nur
noch alle `idle_seconds` abgefragt. Der erste Client weckt alle Quellen sofort
und bekommt sein erstes Bild, sobald frische Daten da sind. Nach dem letzten
Client laeuft der normale Takt noch `linger_seconds` weiter, damit ein Reload
nichts anhaelt.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import random
import socket
import time
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.assignments import Assignments
from app.collectors.asus import AsusClient
from app.collectors.containerstats import ContainerStats, ContainerStatsCollector
from app.collectors.demo import DemoCollector, demo_router, demo_traffic
from app.collectors.host import HostClient
from app.collectors.router import NetClient, RouterClient, RouterSnapshot
from app.config import get_config, get_external_nodes, get_settings, poll_interval
from app.discovery import hint_ip, probe_host, probe_router
from app.i18n import normalize_lang, t
from app.models import HostSnapshot
from app.redact import public_error, public_url
from app.scene import SceneState, build_scene
from app.topology import derive_links

log = logging.getLogger(__name__)

# So lange wartet das erste Bild nach einer Pause hoechstens auf frische Daten.
REFRESH_TIMEOUT_SECONDS = 3.0
# Container-CPU und -Netz sind Differenzen zweier Abrufe. Der erste nach einer
# Pause mittelt ueber die ganze Pause, deshalb folgt der zweite sofort danach.
STATS_RESAMPLE_SECONDS = 1.0
# So lange wird dieselbe Adresse nach einem Fehlschlag nicht erneut probiert.
DETECT_RETRY_SECONDS = 30.0

SOURCE_LABELS = {"host": "Host", "containers": "Container", "router": "Router"}


def _local_ip() -> str | None:
    """Eigene Adresse Richtung Internet, ohne ein Paket zu senden.

    Nur mit --network=host ist das die LAN-IP des Servers; im Bridge-Netz ist
    es die Docker-Bruecke und die Probe scheitert schnell - dann kommt die
    Adresse eben vom ersten Browser-Aufruf.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        return sock.getsockname()[0]
    except OSError:
        return None
    finally:
        sock.close()


class PanoramaHub:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.mode = self.settings.mode
        self.demo = self.mode == "demo"
        lang = normalize_lang(self.settings.panorama_language)
        # auto-Modus ohne Key: Demo, aber sichtbar als Demo mit Grund.
        self.hint: str | None = (
            t(lang, "setup.no_key") if self.demo and self.settings.auto_mode else None
        )
        # Im Live-Modus mit AUTO-URL bleibt der Collector leer, bis der erste
        # Seitenaufruf die Server-Adresse geliefert hat (siehe note_host).
        self.collector: HostClient | DemoCollector | None = None
        if self.demo:
            self.collector = DemoCollector()
        elif not self.settings.detect_host:
            self.collector = HostClient(
                self.settings.host_url,
                self.settings.host_api_key,
                self.settings.host_verify_tls,
            )
        self.host_url: str | None = None if self.settings.detect_host else self.settings.host_url
        self.snapshot = HostSnapshot(
            ok=False,
            error=t(lang, "source.detect" if self.collector is None else "source.no_fetch"),
        )
        self.router: RouterSnapshot | None = None
        self.container_stats: dict[str, ContainerStats] = {}
        self.stats_collector: ContainerStatsCollector | None = (
            None
            if self.demo or not self.settings.docker_stats_enabled
            else ContainerStatsCollector(self.settings.docker_host)
        )
        cfg_router = get_config().get("router") or {}
        self._router_cfg = cfg_router
        self.router_client: RouterClient | None = (
            None
            if self.demo or not self.settings.router_enabled or self.settings.detect_router
            else self._make_router(self.settings.router_url)
        )
        self.lan: list[NetClient] | None = None
        self.lan_source: AsusClient | None = (
            None if self.demo else self._make_lan_source()
        )
        self._detect_task: asyncio.Task | None = None
        self._detect_ip: str | None = None
        self._detect_at = 0.0
        self._router_loop_running = False
        self.traffic: dict[tuple[str, str], float] = {}
        self.external: list[dict[str, Any]] = [dict(n) for n in get_external_nodes()]
        self.assignments = Assignments(self.settings.assignments_path)
        self.state: SceneState = build_scene(
            self.snapshot, self.external, self.traffic, self.mode, hint=self.hint,
            assigned=self.assignments.groups,
        )
        self.clients: set[Any] = set()
        self._tasks: list[asyncio.Task] = []
        self._http = httpx.AsyncClient(timeout=5.0)
        self._idle_seconds = poll_interval("idle_seconds", 60.0)
        self._linger_seconds = poll_interval("linger_seconds", 30.0)
        self._active_until = 0.0
        # Wird beim Wecken gesetzt und ersetzt: wer das alte Event haelt, weiss,
        # dass sein Abruf noch aus dem Ruhebetrieb stammt.
        self._wake = asyncio.Event()
        self._fresh = asyncio.Event()     # erstes Bild darf raus
        self._stale: set[str] = set()     # Quellen ohne Abruf seit dem Wecken
        self._refresh_timer: asyncio.TimerHandle | None = None

    def _make_router(self, url: str) -> RouterClient:
        cfg_router = self._router_cfg
        return RouterClient(
            url,
            self.settings.router_username,
            self.settings.router_password,
            max_clients=int(cfg_router.get("max_clients", 25)),
            ignore_names=list(cfg_router.get("ignore_names") or []),
            clients_seconds=poll_interval("router_clients_seconds", 60.0),
        )

    def _make_lan_source(self) -> AsusClient | None:
        s = self.settings
        options: dict[str, Any] = {
            "max_clients": int(self._router_cfg.get("max_clients", 25)),
            "ignore_names": list(self._router_cfg.get("ignore_names") or []),
        }
        if s.asus_url.strip() and s.asus_username:
            return AsusClient(s.asus_url, s.asus_username, s.asus_password,
                              verify_tls=s.asus_verify_tls, **options)
        return None

    @property
    def router_login_needed(self) -> bool:
        return self.lan_source is not None and self.lan_source.needs_password

    async def router_login(self, password: str) -> bool:
        if not await self.lan_source.login(password):
            return False
        await self._poll_lan()
        self._rebuild()
        return True

    async def set_group(self, key: str, group: str) -> None:
        self.assignments.set(key, group)
        self._rebuild()
        await self.broadcast()

    # -- Adress-Erkennung ----------------------------------------------------

    def note_host(self, host_header: str | None) -> None:
        """Der Browser-Aufruf nennt die Adresse, unter der der Server laeuft."""
        if self.demo or self.collector is not None or not self.settings.detect_host:
            return
        ip = hint_ip(host_header)
        if ip:
            self._start_detection(ip)

    def _start_detection(self, ip: str | None) -> None:
        if not ip or self.collector is not None or not self.settings.detect_host:
            return
        if self._detect_task and not self._detect_task.done():
            return
        # Dieselbe Adresse nicht bei jedem Seitenaufruf neu probieren.
        if ip == self._detect_ip and time.monotonic() - self._detect_at < DETECT_RETRY_SECONDS:
            return
        self._detect_ip = ip
        self._detect_at = time.monotonic()
        self._detect_task = asyncio.create_task(self._detect(ip), name="detect")

    async def _detect(self, ip: str) -> None:
        found = await probe_host(ip)
        if not found:
            log.info("Keine Host-API unter %s gefunden (5000/5001/443/80 probiert)", ip)
            return
        url, verify_tls = found
        log.info("Host-API erkannt: %s", url)
        self.host_url = url
        self.collector = HostClient(url, self.settings.host_api_key, verify_tls)
        router_url = await probe_router(ip) if self.settings.detect_router else None
        if router_url:
            log.info("Router erkannt: %s", router_url)
            self.router_client = self._make_router(router_url)
            self._start_router_loop()
        elif self.settings.detect_router:
            log.info("Kein TR-064-Router im Subnetz von %s gefunden - Router bleibt aus", ip)
        self._wake_sources()

    def _start_router_loop(self) -> None:
        if self.router_client is None or self._router_loop_running:
            return
        self._router_loop_running = True
        self._tasks.append(asyncio.create_task(
            self._poll_loop("router", self._poll_router, "router_seconds", 5.0), name="router"
        ))

    # -- Lebenszyklus --------------------------------------------------------

    async def start(self) -> None:
        log.info("Hub startet im Modus '%s'", self.mode)
        # Events binden sich an den laufenden Event-Loop, deshalb hier neu.
        self._wake, self._fresh = asyncio.Event(), asyncio.Event()
        # Mit --network=host verraet die eigene Adresse den Server schon jetzt;
        # im Bridge-Netz kommt sie mit dem ersten Browser-Aufruf.
        if self.collector is None:
            self._start_detection(_local_ip())
        self._wake_sources()
        loops = {
            "host": self._poll_loop("host", self._poll_host, "host_seconds", 3.0),
            "external": self._poll_loop("external", self._poll_external, "external_seconds", 15.0),
            "broadcast": self._broadcast_loop(),
        }
        if self.stats_collector:
            loops["containers"] = self._stats_loop()
        if self.demo or self.router_client:
            loops["router"] = self._poll_loop("router", self._poll_router, "router_seconds", 5.0)
            self._router_loop_running = True
        if self.lan_source:
            loops["lan"] = self._poll_loop("lan", self._poll_lan, "lan_seconds", 60.0)
        self._tasks = [asyncio.create_task(loop, name=name) for name, loop in loops.items()]

    async def stop(self) -> None:
        if self._detect_task:
            self._detect_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._detect_task
            self._detect_task = None
        if self._refresh_timer:
            self._refresh_timer.cancel()
        self._fresh.set()  # wartende Clients nicht haengen lassen
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await self._http.aclose()
        with contextlib.suppress(Exception):
            await self.collector.aclose()
        for client in (self.router_client, self.stats_collector, self.lan_source):
            if client:
                with contextlib.suppress(Exception):
                    await client.aclose()

    # -- Ruhebetrieb ---------------------------------------------------------

    @property
    def idle(self) -> bool:
        """Niemand schaut zu, die Nachlaufzeit ist um und kein Wecken laeuft."""
        now = asyncio.get_running_loop().time()
        return not self.clients and now >= self._active_until and self._fresh.is_set()

    def _keep_active(self) -> None:
        self._active_until = asyncio.get_running_loop().time() + self._linger_seconds

    def _wake_sources(self) -> None:
        """Alle Quellen sofort abfragen und das erste Bild so lange zurueckhalten."""
        # Quellen, die schon vorher nicht antworteten, zeigen nichts Altes an -
        # auf deren Timeout muss niemand warten.
        self._stale = {"host"}
        if self.stats_collector and self.stats_collector.available:
            self._stale.add("containers")
        if self.router and self.router.ok:
            self._stale.add("router")
        # Externe Knoten warten nicht mit (eine ausgeschaltete Kiste kostet den
        # vollen Timeout), gelten aber bis zur naechsten Antwort als unbekannt.
        for node in self.external:
            for key in ("_online", "_state", "_load"):
                node.pop(key, None)

        self._fresh.clear()
        if self._refresh_timer:
            self._refresh_timer.cancel()
        self._refresh_timer = asyncio.get_running_loop().call_later(
            REFRESH_TIMEOUT_SECONDS, self._release_first_image
        )
        self._wake.set()
        self._wake = asyncio.Event()

    def _release_first_image(self) -> None:
        self._fresh.set()
        self._rebuild()

    def _touch(self) -> None:
        """Jemand schaut zu: Ruhebetrieb beenden, Nachlaufzeit neu starten."""
        if self.idle:
            self._wake_sources()
        self._keep_active()

    async def ensure_fresh(self) -> None:
        """Nach einer Pause auf frische Daten warten, sonst sofort fertig."""
        self._touch()
        await self._fresh.wait()

    # -- Loops ---------------------------------------------------------------

    async def _poll_loop(
        self,
        name: str,
        poll: Callable[[], Awaitable[None]],
        key: str,
        default: float,
        resample: float | None = None,
    ) -> None:
        """Eine Quelle im Takt abfragen. `resample` verkuerzt den Abstand zum
        zweiten Abruf nach dem Wecken."""
        interval = poll_interval(key, default)
        wake = None
        while True:
            woken, wake = wake is not self._wake, self._wake
            try:
                await poll()
                if wake is self._wake:
                    self._stale.discard(name)
                if not self._stale:
                    self._fresh.set()
                self._rebuild()
            except Exception:
                log.exception("Abruf '%s' fehlgeschlagen", name)

            delay: float | None = interval
            if woken and resample:
                delay = min(resample, interval)
            elif self.idle:
                delay = max(self._idle_seconds, interval) if self._idle_seconds > 0 else None
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(wake.wait(), delay)

    async def _poll_host(self) -> None:
        if self.collector is None:
            return  # Adresse noch unbekannt - wartet auf den ersten Seitenaufruf
        self.snapshot = await self.collector.fetch()
        if self.demo:
            self.traffic = demo_traffic(self.snapshot)

    async def _poll_external(self) -> None:
        await asyncio.gather(*(self._check_external(node) for node in self.external))

    async def _check_external(self, node: dict[str, Any]) -> None:
        url = node.get("healthcheck_url")
        if self.demo:
            # Im Demo-Modus so tun, als antwortete das Geraet.
            node["_online"] = True
            node["_state"] = "online"
            node["_load"] = round(
                0.25 + 0.25 * math.sin(time.time() / 17) + random.uniform(0, 0.1), 3
            )
            return
        if not url:
            node["_online"], node["_state"] = False, "no-url"
            return
        try:
            started = time.perf_counter()
            resp = await self._http.get(url)
            latency = time.perf_counter() - started
            node["_online"] = resp.status_code < 400
            node["_state"] = f"HTTP {resp.status_code} ({latency * 1000:.0f} ms)"
            node["_load"] = min(1.0, latency / 2.0)
            node.pop("_error", None)
        except Exception as exc:  # noqa: BLE001
            error = public_error(exc)
            # Nur beim Wechsel, und ohne Exception-Text: der kann die URL nennen.
            if node.get("_error") != error:
                log.warning("Healthcheck '%s' (%s) fehlgeschlagen: %s",
                            node.get("name"), public_url(url), type(exc).__name__)
            node["_online"], node["_state"], node["_load"] = False, error, 0.0
            node["_error"] = error

    async def _stats_loop(self) -> None:
        await self.stats_collector.ping()
        await self._poll_loop(
            "containers", self._poll_stats, "containers_seconds", 5.0, resample=STATS_RESAMPLE_SECONDS
        )

    async def _poll_stats(self) -> None:
        self.container_stats = await self.stats_collector.stats()

    async def _poll_router(self) -> None:
        if self.demo:
            self.router = demo_router()
            return
        if self.router_client is None:
            return
        self.router = await self.router_client.fetch()

    async def _poll_lan(self) -> None:
        self.lan = await self.lan_source.fetch()

    async def _broadcast_loop(self) -> None:
        interval = poll_interval("broadcast_seconds", 2.0)
        while True:
            await asyncio.sleep(interval)
            await self.broadcast()

    # -- Zustand & Verteilung ------------------------------------------------

    def _rebuild(self) -> None:
        # Die Host-API kennt keine Metriken pro Container - die kommen von der
        # Container-Engine und werden hier auf den Bestand gelegt.
        for container in self.snapshot.containers:
            stats = self.container_stats.get(container.name)
            if not stats:
                continue
            if stats.cpu_percent is not None:
                container.cpu_percent = stats.cpu_percent
            if stats.mem_bytes is not None:
                container.mem_bytes = stats.mem_bytes
            if stats.mem_percent is not None:
                container.mem_percent = stats.mem_percent
            container.net_rx = stats.net_rx
            container.net_tx = stats.net_tx

        links = derive_links(
            self.snapshot.containers,
            ignore_networks=set(get_config().get("topology", {}).get("ignore_networks") or []),
        )
        self.state = build_scene(
            self.snapshot, self.external, self.traffic,
            self.mode, self.router, links, hint=self.hint, lan=self.lan,
            host_ip=urlsplit(self.host_url or "").hostname,
            assigned=self.assignments.groups,
        )
        self.state.router_login = self.router_login_needed
        # Nach dem Wecken keine Antwort: der Stand ist aus der Pause und darf
        # nicht als live durchgehen.
        if self._stale and self._fresh.is_set() and self.state.source_ok:
            names = ", ".join(SOURCE_LABELS[name] for name in sorted(self._stale))
            self.state.source_ok = False
            self.state.source_error = t(self.state.lang, "source.stale", names=names)

    def payload(self) -> str:
        return self.state.model_dump_json()

    async def register(self, ws: Any) -> None:
        self._touch()
        self.clients.add(ws)
        await self._fresh.wait()
        await ws.send_text(self.payload())  # sofort ein Bild, nicht erst nach 2 s
        log.info("Client verbunden (%d aktiv)", len(self.clients))

    def unregister(self, ws: Any) -> None:
        if ws not in self.clients:
            return
        self.clients.discard(ws)
        self._keep_active()
        log.info("Client getrennt (%d aktiv)", len(self.clients))

    async def broadcast(self) -> None:
        if not self.clients or not self._fresh.is_set():
            return
        message = self.payload()
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(message)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.unregister(ws)
