"""Router-Anbindung ueber TR-064 (SOAP, Port 49000).

Bewusst zweistufig, weil Router unterschiedlich streng sind:

  * WAN-Durchsatz, Leitungsstatus und Uptime liegen im UPnP-IGD-Zweig
    (/igdupnp/...) und sind aus dem LAN **ohne Zugangsdaten** lesbar.
  * Die Liste der verbundenen Geraete liegt im TR-064-Zweig (/upnp/...)
    und verlangt Digest-Auth.

Ohne Zugangsdaten funktioniert also alles ausser der Geraeteliste - das ist der
Normalfall und soll nicht wie ein Fehler aussehen.

Voraussetzung fuer die Geraeteliste: im Router unter
Heimnetz -> Netzwerk -> Netzwerkeinstellungen "Zugriff fuer Anwendungen zulassen".
"""

from __future__ import annotations

import logging
import time
import xml.etree.ElementTree as ET
from typing import Any

import httpx
from pydantic import BaseModel, Field

from app.redact import log_error, public_error

log = logging.getLogger(__name__)

IGD_WAN_COMMON = ("/igdupnp/control/WANCommonIFC1",
                  "urn:schemas-upnp-org:service:WANCommonInterfaceConfig:1")
IGD_WAN_IP = ("/igdupnp/control/WANIPConn1",
              "urn:schemas-upnp-org:service:WANIPConnection:1")
TR064_HOSTS = ("/upnp/control/hosts", "urn:dslforum-org:service:Hosts:1")

ENVELOPE = (
    '<?xml version="1.0"?>'
    '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"'
    ' s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
    '<s:Body><u:{action} xmlns:u="{service}">{args}</u:{action}></s:Body></s:Envelope>'
)


class NetClient(BaseModel):
    name: str
    ip: str = ""
    mac: str = ""
    interface: str = ""       # Ethernet | 802.11 | ...
    active: bool = False
    type: int | None = None   # ASUS device category code, 0 = unknown, None = not reported


class RouterSnapshot(BaseModel):
    ok: bool = True
    error: str | None = None
    connected: bool = False
    access_type: str = ""             # Fiber, DSL, ...
    link_up: bool = False
    uptime_seconds: int = 0
    rate_up: int = 0                  # Bytes/s
    rate_down: int = 0                # Bytes/s
    max_up: int = 0                   # Bit/s
    max_down: int = 0                 # Bit/s
    total_sent: int = 0
    total_received: int = 0
    clients: list[NetClient] = Field(default_factory=list)
    clients_available: bool = False   # nur mit Zugangsdaten

    @property
    def load_up(self) -> float:
        return min(1.0, self.rate_up * 8 / self.max_up) if self.max_up else 0.0

    @property
    def load_down(self) -> float:
        return min(1.0, self.rate_down * 8 / self.max_down) if self.max_down else 0.0


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _to_int(v: Any) -> int:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return 0


class RouterClient:
    def __init__(
        self,
        url: str = "http://router.local:49000",
        username: str = "",
        password: str = "",
        timeout: float = 6.0,
        max_clients: int = 30,
        ignore_names: list[str] | None = None,
        clients_seconds: float = 60.0,
    ):
        self.url = url.rstrip("/")
        self.max_clients = max_clients
        self.ignore_names = [n.lower() for n in (ignore_names or [])]
        self._auth = (
            httpx.DigestAuth(username or "admin", password) if password else None
        )
        self._client = httpx.AsyncClient(timeout=timeout)
        self._host_list_path: str | None = None
        self._auth_failed = False
        # Die Geraeteliste ist gross und aendert sich selten -> eigener Takt.
        self.clients_seconds = clients_seconds
        self._clients: list[NetClient] = []
        self._clients_due = 0.0

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _soap(
        self, endpoint: tuple[str, str], action: str, args: str = "", auth: bool = False
    ) -> dict[str, str]:
        path, service = endpoint
        body = ENVELOPE.format(action=action, service=service, args=args)
        resp = await self._client.post(
            self.url + path,
            content=body.encode("utf-8"),
            headers={
                "Content-Type": 'text/xml; charset="utf-8"',
                "SoapAction": f"{service}#{action}",
            },
            auth=self._auth if auth else None,
        )
        if resp.status_code == 401:
            raise PermissionError(f"{action}: Router verlangt Zugangsdaten")
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        out: dict[str, str] = {}
        for elem in root.iter():
            tag = _strip_ns(elem.tag)
            if tag.startswith("New") and elem.text is not None:
                out[tag] = elem.text
        return out

    async def fetch(self) -> RouterSnapshot:
        snap = RouterSnapshot()
        try:
            addon = await self._soap(IGD_WAN_COMMON, "GetAddonInfos")
            snap.rate_up = _to_int(addon.get("NewByteSendRate"))
            snap.rate_down = _to_int(addon.get("NewByteReceiveRate"))
            snap.total_sent = _to_int(
                addon.get("NewX_AVM_DE_TotalBytesSent64") or addon.get("NewTotalBytesSent")
            )
            snap.total_received = _to_int(
                addon.get("NewX_AVM_DE_TotalBytesReceived64")
                or addon.get("NewTotalBytesReceived")
            )
            snap.access_type = addon.get("NewX_AVM_DE_WANAccessType", "")
        except Exception as exc:  # noqa: BLE001
            log.warning("Router nicht erreichbar: %s", log_error(exc))
            return RouterSnapshot(ok=False, error=public_error(exc))

        # Ab hier ist alles Kuer - einzelne Ausfaelle duerfen den Rest nicht kippen.
        try:
            link = await self._soap(IGD_WAN_COMMON, "GetCommonLinkProperties")
            snap.max_up = _to_int(link.get("NewLayer1UpstreamMaxBitRate"))
            snap.max_down = _to_int(link.get("NewLayer1DownstreamMaxBitRate"))
            snap.link_up = link.get("NewPhysicalLinkStatus", "").lower() == "up"
            snap.access_type = snap.access_type or link.get("NewWANAccessType", "")
        except Exception as exc:  # noqa: BLE001
            log.debug("Router Link-Eigenschaften nicht lesbar: %s", exc)

        try:
            status = await self._soap(IGD_WAN_IP, "GetStatusInfo")
            snap.connected = status.get("NewConnectionStatus", "").lower() == "connected"
            snap.uptime_seconds = _to_int(status.get("NewUptime"))
        except Exception as exc:  # noqa: BLE001
            log.debug("Router Verbindungsstatus nicht lesbar: %s", exc)
            snap.connected = snap.link_up

        if self._auth and not self._auth_failed:
            try:
                if time.monotonic() >= self._clients_due:
                    self._clients = await self._fetch_clients()
                    self._clients_due = time.monotonic() + self.clients_seconds
                snap.clients = self._clients
                snap.clients_available = True
            except PermissionError as exc:
                self._auth_failed = True   # nicht bei jedem Poll erneut anlaufen
                log.warning("Router-Geraeteliste: %s", exc)
            except Exception as exc:  # noqa: BLE001
                log.debug("Router-Geraeteliste nicht lesbar: %s", exc)

        return snap

    async def _fetch_clients(self) -> list[NetClient]:
        """Geraeteliste in einem Rutsch.

        Manche Router kennen schnell ueber hundert Eintraege (auch laengst verschwundene).
        Sie einzeln per GetGenericHostEntry zu holen waere ein Request pro Geraet -
        deshalb der Sonderweg des Herstellers: eine XML-Datei mit allen Eintraegen.
        """
        if not self._host_list_path:
            res = await self._soap(TR064_HOSTS, "X_AVM-DE_GetHostListPath", auth=True)
            path = next((v.strip() for k, v in res.items() if "HostListPath" in k), "")
            # Der Wert wird an die Router-URL angehaengt. Ohne "/" am Anfang
            # koennte er den Host austauschen ("@fremd.example/x").
            if path and not path.startswith("/"):
                raise ValueError("Router liefert keinen Pfad fuer die Geraeteliste")
            self._host_list_path = path
        if not self._host_list_path:
            return []

        resp = await self._client.get(self.url + self._host_list_path, auth=self._auth)
        if resp.status_code == 401:
            raise PermissionError("Geraeteliste: Zugangsdaten abgelehnt")
        resp.raise_for_status()

        clients: list[NetClient] = []
        for item in ET.fromstring(resp.text):
            f = {_strip_ns(c.tag): (c.text or "") for c in item}
            if f.get("Active", "0") not in ("1", "true", "True"):
                continue   # nur was gerade wirklich da ist
            name = f.get("HostName") or f.get("IPAddress") or "?"
            if any(pattern in name.lower() for pattern in self.ignore_names):
                continue
            clients.append(
                NetClient(
                    name=name,
                    ip=f.get("IPAddress", ""),
                    mac=f.get("MACAddress", ""),
                    interface=f.get("InterfaceType", ""),
                    active=True,
                )
            )
        clients.sort(key=lambda c: c.name.lower())
        return clients[: self.max_clients]
