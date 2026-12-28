"""Aggregation: aus Rohdaten wird der Scene State, den der Browser rendert.

Der Client soll moeglichst dumm bleiben - Gruppenzuordnung, Farben, Normalisierung
der Lastwerte und Cluster-Anker passieren hier, damit die Szene reproduzierbar ist.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.collectors.router import NetClient, RouterSnapshot
from app.config import get_config, get_settings
from app.i18n import both, normalize_lang
from app.models import HostInfo, HostSnapshot
from app.redact import public_url
from app.topology import Link

HOST_ID = "host"
ROUTER_ID = "router"
INTERNET_ID = "internet"


class SceneNode(BaseModel):
    id: str
    label: str
    kind: str = "container"          # host | container | external
    group: str = "default"
    key: str = ""              # stable name for saving a group choice, "" = fixed group
    chosen: str = ""           # group picked in the web UI, "" = automatic
    state: str = "running"
    online: bool = True
    load: float = 0.0                # 0..1, visuell normalisiert
    cpu_percent: float | None = None
    mem_percent: float | None = None
    mem_bytes: int | None = None
    traffic: float = 0.0             # 0..1, aus gemessenem Durchsatz
    throughput: int | None = None    # Bytes/s, gemessen (None = keine Quelle)
    links: int = 0                   # Anzahl Nachbarn ueber link-/traffic-Kanten
    image: str = ""
    status: str = ""
    status_i18n: dict[str, str] = Field(default_factory=dict)
    created: datetime | None = None
    ports: list[str] = Field(default_factory=list)
    pin: list[float] | None = None   # feste Position aus config.yaml


class SceneEdge(BaseModel):
    source: str
    target: str
    weight: float = 0.1              # 0..1 -> Partikeldichte
    kind: str = "host"               # host | traffic | link
    reason: str = ""                 # woher die Kante stammt (bei kind=link)


class SceneGroup(BaseModel):
    id: str
    label: str
    label_i18n: dict[str, str] = Field(default_factory=dict)
    color: str
    anchor: list[float]              # Cluster-Zentrum fuers Force-Layout
    count: int = 0


class SceneState(BaseModel):
    ts: datetime = Field(default_factory=datetime.now)
    mode: str = "demo"
    lang: str = "de"
    source_ok: bool = True
    source_error: str | None = None
    # Hinweis fuer die UI, z.B. "Demo, weil kein API-Key gesetzt ist".
    hint: str | None = None
    # The UI asks for the router password while this is true.
    router_login: bool = False
    host: HostInfo = Field(default_factory=HostInfo)
    groups: list[SceneGroup] = Field(default_factory=list)
    nodes: list[SceneNode] = Field(default_factory=list)
    edges: list[SceneEdge] = Field(default_factory=list)


def _norm_throughput(bytes_per_second: int | None) -> float:
    """Bytes/s -> 0..1, logarithmisch gegen ~10 MB/s. Ein Dienst mit 50 KB/s
    soll sichtbar sein, ohne dass ein Plex-Stream alles andere plattmacht."""
    if not bytes_per_second or bytes_per_second <= 0:
        return 0.0
    return min(1.0, math.log1p(bytes_per_second / 1024) / math.log1p(10000))


def _norm_load(cpu: float | None) -> float:
    """CPU% -> 0..1. Logarithmisch, damit auch 2% sichtbar sind und 200% nicht
    alles andere plattmacht."""
    if not cpu or cpu <= 0:
        return 0.0
    return min(1.0, math.log1p(cpu) / math.log1p(60))


def classify(name: str, image: str, groups_cfg: dict[str, Any]) -> str:
    haystack = f"{name} {image}".lower()
    for gid, cfg in groups_cfg.items():
        for pattern in cfg.get("match") or []:
            if pattern.lower() in haystack:
                return gid
    return "default"


def _device_key(text: str) -> str:
    """"Home Assistant", "home-assistant" and "homeassistant" are one device."""
    return "".join(ch for ch in text.lower() if ch.isalnum())


def _anchors(group_ids: list[str], overrides: dict[str, Any] | None = None) -> dict[str, list[float]]:
    """Gruppen als Fibonacci-Spirale auf einer Kugel um den Host verteilen.

    Ein flacher Ring reicht ab etwa sechs Gruppen nicht mehr - die Cluster
    ueberlappen sich in der Bildmitte. Auf der Kugel haben alle denselben
    Abstand zueinander, und beim Drehen entsteht echte Raumtiefe.
    Deterministisch, damit die Szene wiedererkennbar bleibt.
    """
    n = max(1, len(group_ids))
    radius = 56.0
    golden = math.pi * (3 - math.sqrt(5))
    overrides = overrides or {}
    out: dict[str, list[float]] = {}
    for i, gid in enumerate(group_ids):
        if gid in overrides:
            out[gid] = [float(v) for v in overrides[gid]]
            continue
        y = 1 - (i / max(1, n - 1)) * 2 if n > 1 else 0.0
        r = math.sqrt(max(0.0, 1 - y * y))
        theta = i * golden
        out[gid] = [
            round(math.cos(theta) * r * radius, 2),
            round(y * radius * 0.6, 2),   # etwas flacher als eine echte Kugel
            round(math.sin(theta) * r * radius, 2),
        ]
    return out


def build_scene(
    snapshot: HostSnapshot,
    external: Iterable[dict[str, Any]] = (),
    traffic: dict[tuple[str, str], float] | None = None,
    mode: str = "demo",
    router: RouterSnapshot | None = None,
    links: list[Link] | None = None,
    lang: str | None = None,
    hint: str | None = None,
    lan: list[NetClient] | None = None,
    host_ip: str | None = None,
    assigned: dict[str, str] | None = None,
) -> SceneState:
    lang = normalize_lang(lang or get_settings().panorama_language)
    cfg = get_config()
    groups_cfg: dict[str, Any] = cfg.get("groups") or {}
    default_cfg = cfg.get("default_group") or {
        "label": "Sonstiges", "label_en": "Other", "color": "#8a94a6",
    }

    def node_status(n: SceneNode, variants: dict[str, str]) -> None:
        n.status_i18n = variants
        n.status = variants[lang]
    pinned: dict[str, list[float]] = (cfg.get("layout") or {}).get("pinned") or {}

    group_ids = [*groups_cfg.keys(), "default"]
    anchors = _anchors(group_ids, (cfg.get('layout') or {}).get('anchors'))

    host_node = SceneNode(
        id=HOST_ID,
        label=snapshot.host.name or "host",
        kind="host",
        group="infra" if "infra" in groups_cfg else "default",
        state=snapshot.host.array_state or "unknown",
        load=_norm_load(snapshot.host.cpu_percent),
        cpu_percent=snapshot.host.cpu_percent,
        mem_percent=snapshot.host.mem_percent,
        mem_bytes=snapshot.host.mem_total_bytes,
        created=snapshot.host.uptime,
        pin=pinned.get(HOST_ID, [0.0, 0.0, 0.0]),
    )
    node_status(host_node, both(
        "host.status",
        state=snapshot.host.array_state or "?",
        healthy=snapshot.host.disks_healthy or 0,
        total=snapshot.host.disks_total or 0,
    ))
    nodes: list[SceneNode] = [host_node]
    edges: list[SceneEdge] = []

    for c in snapshot.containers:
        gid = classify(c.name, c.image, groups_cfg)
        nodes.append(
            SceneNode(
                id=c.id,
                label=c.name,
                kind="container",
                group=gid,
                state=c.state,
                online=c.running,
                load=_norm_load(c.cpu_percent) if c.running else 0.0,
                cpu_percent=c.cpu_percent,
                mem_percent=c.mem_percent,
                mem_bytes=c.mem_bytes,
                image=c.image,
                status=c.status,
                created=c.created,
                ports=c.ports,
                throughput=(
                    (c.net_rx or 0) + (c.net_tx or 0)
                    if c.net_rx is not None or c.net_tx is not None
                    else None
                ),
                pin=pinned.get(c.name),
            )
        )
        # Jeder Container haengt am Host - das ist das Skelett der Szene.
        edges.append(
            SceneEdge(source=HOST_ID, target=c.id, kind="host",
                      weight=0.06 + 0.10 * _norm_load(c.cpu_percent) if c.running else 0.02)
        )

    for vm in snapshot.vms:
        # VMs bekommen eine eigene Gruppe statt einer Namenszuordnung - sie sind
        # strukturell etwas anderes als ein Container, nicht bloss eine Kategorie.
        vm_node = SceneNode(
            id=vm.id,
            label=vm.name,
            kind="vm",
            group="vm" if "vm" in groups_cfg else "default",
            state=vm.state,
            online=vm.running,
            load=0.0,
            image=vm.template,
            pin=pinned.get(vm.name),
        )
        node_status(
            vm_node,
            both("vm.status_template", template=vm.template) if vm.template
            else both("vm.status"),
        )
        nodes.append(vm_node)
        edges.append(
            SceneEdge(source=HOST_ID, target=vm.id, kind="host",
                      weight=0.12 if vm.running else 0.02)
        )

    for ext in external:
        eid = f"ext:{ext.get('name', 'extern')}"
        gid = ext.get("group") or "default"
        ext_status = public_url(ext.get("healthcheck_url"))
        nodes.append(
            SceneNode(
                id=eid,
                label=str(ext.get("name", "extern")),
                kind="external",
                group=gid if gid in groups_cfg else "default",
                state=str(ext.get("_state", "unknown")),
                online=bool(ext.get("_online", False)),
                load=float(ext.get("_load", 0.0) or 0.0),
                status=ext_status,
                status_i18n={"de": ext_status, "en": ext_status},
                pin=pinned.get(str(ext.get("name", ""))),
            )
        )
        edges.append(SceneEdge(source=HOST_ID, target=eid, kind="host", weight=0.05))

    by_node = {n.id: n for n in nodes}
    for link in links or []:
        if link.source not in by_node or link.target not in by_node:
            continue
        # Die Partikeldichte kommt aus dem *gemessenen* Durchsatz beider Enden.
        # Ohne Messung bleibt eine duenne Linie ohne Fluss - lieber ehrlich
        # statisch als eine erfundene Bewegung.
        a = _norm_throughput(by_node[link.source].throughput)
        b = _norm_throughput(by_node[link.target].throughput)
        flow = min(a, b)
        edges.append(
            SceneEdge(
                source=link.source,
                target=link.target,
                kind="link",
                weight=round(0.05 + 0.95 * flow, 3),
                reason=link.reason,
            )
        )

    # The LAN source (ASUS router), if it answered, replaces the router's device list. The server
    # itself is already in the scene, so drop it by IP.
    if lan is not None:
        lan = [c for c in lan if not host_ip or c.ip != host_ip]
    if router and router.ok:
        if lan is not None:
            router = router.model_copy(update={"clients": lan, "clients_available": True})
        nodes.extend(_network_nodes(router, groups_cfg, pinned, lang))
        edges.extend(_network_edges(router, nodes))
    elif lan:
        # No TR-064 router: a plain LAN node without WAN figures.
        stub = RouterSnapshot(clients=lan, clients_available=True)
        lan_node = _network_nodes(stub, groups_cfg, pinned, lang)[1]
        lan_node.label, lan_node.state, lan_node.online = "LAN", "up", True
        lan_node.status_i18n = both("lan.status")
        lan_node.status = lan_node.status_i18n[lang]
        nodes.append(lan_node)
        nodes.extend(_network_nodes(stub, groups_cfg, pinned, lang)[2:])
        # Same edges as with a router, minus the internet uplink.
        edges.extend(e for e in _network_edges(stub, nodes) if e.source != INTERNET_ID)

    known = {n.id for n in nodes}
    for (src, dst), weight in (traffic or {}).items():
        if src in known and dst in known:
            edges.append(
                SceneEdge(source=src, target=dst, kind="traffic",
                          weight=round(min(1.0, max(0.0, weight)), 3))
            )

    # Verbindungen im Detailpanel = alle gezeichneten Dienstkanten: abgeleitete
    # (link) und gemessene bzw. simulierte (traffic). Nur die Sternkanten zum
    # Host zaehlen nicht. Ein Paar mit link- UND traffic-Kante zaehlt einmal.
    # Vorher wurden nur link-Kanten gezaehlt - im Demo-Modus gibt es aber nur
    # traffic-Kanten, also stand dort "keine" neben sichtbaren Linien.
    neighbours: dict[str, set[str]] = {}
    for e in edges:
        if e.kind in ("link", "traffic") and e.source != e.target:
            neighbours.setdefault(e.source, set()).add(e.target)
            neighbours.setdefault(e.target, set()).add(e.source)
    for n in nodes:
        n.links = len(neighbours.get(n.id, ()))

    # Traffic pro Knoten. Wo es eine Messung gibt, zaehlt nur die. Sonst die
    # anliegenden Traffic-Kanten (Demo-Modus, WAN) - aber niemals die bloss
    # abgeleiteten Strukturkanten, sonst behauptet das Panel Verkehr, den
    # niemand gemessen hat.
    activity: dict[str, float] = {}
    for e in edges:
        if e.kind != "traffic":
            continue
        activity[e.source] = activity.get(e.source, 0.0) + e.weight
        activity[e.target] = activity.get(e.target, 0.0) + e.weight
    for n in nodes:
        if n.throughput is not None:
            n.traffic = round(_norm_throughput(n.throughput), 3)
        else:
            n.traffic = round(min(1.0, activity.get(n.id, 0.0)), 3)

    # Choices made in the web UI beat every other rule. Containers are keyed by
    # name (their id changes on recreate), LAN devices by MAC (their node id).
    for n in nodes:
        if n.kind not in ("container", "vm", "client", "external"):
            continue
        n.key = n.id if n.kind == "client" else f"{n.kind}:{n.label}"
        choice = (assigned or {}).get(n.key, "")
        if choice in group_ids:
            n.group = n.chosen = choice

    counts: dict[str, int] = {}
    for n in nodes:
        counts[n.group] = counts.get(n.group, 0) + 1

    def group_labels(gid: str) -> dict[str, str]:
        gcfg = groups_cfg.get(gid) or default_cfg
        de = str(gcfg.get("label") or gcfg.get("label_en") or gid)
        en = str(gcfg.get("label_en") or gcfg.get("label") or gid)
        return {"de": de, "en": en}

    scene_groups = [
        SceneGroup(
            id=gid,
            label=group_labels(gid)[lang],
            label_i18n=group_labels(gid),
            color=str((groups_cfg.get(gid) or default_cfg).get("color", "#8a94a6")),
            anchor=anchors[gid],
            count=counts.get(gid, 0),
        )
        for gid in group_ids
    ]

    return SceneState(
        mode=mode,
        lang=lang,
        source_ok=snapshot.ok,
        source_error=snapshot.error,
        hint=hint,
        host=snapshot.host,
        groups=scene_groups,
        nodes=nodes,
        edges=edges,
    )


# -- Netzwerkseite (Router) ------------------------------------------------


def _wan_weight(bytes_per_second: int) -> float:
    """Bytes/s -> 0..1. Logarithmisch gegen ~20 MB/s: sonst waere der Alltag
    (ein paar hundert KB/s) auf einer 340-Mbit-Leitung optisch immer null."""
    if bytes_per_second <= 0:
        return 0.0
    return min(1.0, math.log1p(bytes_per_second / 1024) / math.log1p(20000))


def _fmt_rate(bytes_per_second: int) -> str:
    if bytes_per_second >= 1024**2:
        return f"{bytes_per_second / 1024**2:.1f} MB/s"
    return f"{bytes_per_second / 1024:.0f} KB/s"


def _network_nodes(
    router: RouterSnapshot,
    groups_cfg: dict[str, Any],
    pinned: dict[str, list[float]],
    lang: str = "de",
) -> list[SceneNode]:
    gid = "net" if "net" in groups_cfg else "default"
    up_h = router.uptime_seconds // 3600

    def with_status(node: SceneNode, variants: dict[str, str]) -> SceneNode:
        # Bewusst innerhalb dieser Funktion genutzt, damit _network_nodes auch
        # direkt (ohne build_scene) aufrufbar bleibt.
        node.status_i18n = variants
        node.status = variants[lang]
        return node

    nodes = [
        with_status(
            SceneNode(
                id=INTERNET_ID,
                label="Internet",
                kind="internet",
                group=gid,
                state="connected" if router.connected else "disconnected",
                online=router.connected,
                load=max(router.load_up, router.load_down),
                traffic=max(_wan_weight(router.rate_up), _wan_weight(router.rate_down)),
                pin=pinned.get(INTERNET_ID),
            ),
            both(
                "wan.status",
                access=router.access_type or "WAN",
                down=round(router.max_down / 1e6),
                up=round(router.max_up / 1e6),
                hours=up_h,
            ),
        ),
        with_status(
            SceneNode(
                id=ROUTER_ID,
                label="Router",
                kind="router",
                group=gid,
                state="up" if router.link_up else "down",
                online=router.link_up,
                load=max(router.load_up, router.load_down),
                traffic=max(_wan_weight(router.rate_up), _wan_weight(router.rate_down)),
                pin=pinned.get(ROUTER_ID),
            ),
            both(
                "router.rates",
                down=_fmt_rate(router.rate_down),
                up=_fmt_rate(router.rate_up),
            ),
        ),
    ]
    if router.clients_available:
        key = "router.clients_active_one" if len(router.clients) == 1 \
            else "router.clients_active_many"
        nodes[1].ports = [both(key, n=len(router.clients))[lang]]

    # Geraete, die wir schon als Container/Host/VM kennen, tauchen nicht doppelt
    # auf - sie bekommen stattdessen nur eine Kante zum Router.
    client_gid = "clients" if "clients" in groups_cfg else gid
    # A group lists the router's device category codes it collects (`types`).
    by_type = {t: g for g, cfg in groups_cfg.items() for t in cfg.get("types") or []}
    # The user's own assignments (`devices`: IP or name -> group) beat the router's guess.
    chosen = {
        _device_key(str(k)): g
        for k, g in (get_config().get("devices") or {}).items() if g in groups_cfg
    }
    for client in router.clients:
        group = (
            chosen.get(_device_key(client.ip)) if client.ip else None
        ) or chosen.get(_device_key(client.name))
        nodes.append(
            SceneNode(
                id=f"net:{client.mac or client.ip or client.name}",
                label=client.name,
                kind="client",
                group=group or by_type.get(client.type, client_gid),
                state=client.interface or "active",
                online=True,
                load=0.0,
                status=f"{client.ip} - {client.interface or 'LAN'}"
                + ("" if client.type is None else f" - type {client.type}"),
                ports=[client.mac] if client.mac else [],
            )
        )
    return nodes


def _network_edges(router: RouterSnapshot, nodes: list[SceneNode]) -> list[SceneEdge]:
    """Internet -> Router -> Host/Geraete. Das Gewicht der WAN-Kante ist der
    tatsaechliche Durchsatz, deshalb pulsiert sie sichtbar mit."""
    wan = max(_wan_weight(router.rate_up), _wan_weight(router.rate_down))
    edges = [
        SceneEdge(source=INTERNET_ID, target=ROUTER_ID, kind="traffic", weight=max(0.05, wan)),
        SceneEdge(source=ROUTER_ID, target=HOST_ID, kind="host", weight=0.22),
    ]
    known = {n.label.lower(): n.id for n in nodes if n.kind in ("container", "vm", "host")}
    for n in nodes:
        if n.kind != "client":
            continue
        match = known.get(n.label.lower())
        if match:
            n.id = ""   # Duplikat: wird unten aussortiert
            edges.append(SceneEdge(source=ROUTER_ID, target=match, kind="host", weight=0.1))
        else:
            edges.append(SceneEdge(source=ROUTER_ID, target=n.id, kind="host", weight=0.07))
    nodes[:] = [n for n in nodes if n.id]
    return edges
