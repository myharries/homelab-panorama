"""FastAPI-App: liefert die statischen Frontend-Dateien aus und pusht den
Scene State per WebSocket. Ein Prozess, ein Container."""

from __future__ import annotations

import hashlib
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.hub import PanoramaHub
from app.i18n import normalize_lang, t
from app.security import HostGuard, HostGuardMiddleware

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

logging.basicConfig(
    level=get_settings().log_level.upper(),
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
# httpx schreibt auf INFO jede URL komplett ins Log, auch Tokens darin; httpcore
# auf DEBUG den Wert eines ungueltigen Headers (API-Key).
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
log = logging.getLogger("panorama")

hub = PanoramaHub()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await hub.start()
    try:
        yield
    finally:
        await hub.stop()


app = FastAPI(title="Homelab Panorama", lifespan=lifespan)

# Schutz gegen DNS-Rebinding und Cross-Site-WebSocket-Hijacking, siehe
# app/security.py. Gilt fuer alle Routen inkl. /ws, /api/state und /healthz.
guard = HostGuard(get_settings().panorama_allowed_hosts)
app.add_middleware(HostGuardMiddleware, guard=guard)
# The router locks logins after repeated failures; anyone on the LAN can reach the form.
LOGIN_COOLDOWN_SECONDS = 30.0
_login_blocked_until = 0.0


@app.middleware("http")
async def learn_host(request, call_next):
    """Erster Seitenaufruf verraet die Adresse des Servers (app/discovery.py)."""
    hub.note_host(request.headers.get("host"))
    return await call_next(request)


@app.middleware("http")
async def cache_headers(request, call_next):
    """Eigene HTML/CSS/JS-Dateien immer per ETag neu validieren lassen.
    Ohne Cache-Control cachen Browser heuristisch und mischen nach einem
    Update neues HTML mit altem CSS/JS. Die 3D-Engine (vendor) aendert sich
    nicht und darf laenger im Cache bleiben."""
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/vendor/"):
        response.headers["Cache-Control"] = "public, max-age=86400"
    elif path == "/" or path.endswith((".html", ".js", ".css")):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/healthz")
async def healthz() -> JSONResponse:
    lang = normalize_lang(get_settings().panorama_language)
    if hub.demo:
        host_status = t(lang, "health.demo")
    elif hub.collector is None:
        host_status = t(lang, "health.detect")
    elif hub.state.source_ok:
        host_status = t(lang, "health.ok")
    else:
        host_status = t(lang, "health.error", error=hub.state.source_error or "?")
    if not hub.stats_collector:
        container_stats = t(lang, "health.off")
    elif hub.stats_collector.available:
        container_stats = t(lang, "health.containers", n=len(hub.container_stats))
    else:
        container_stats = t(lang, "health.unreachable", error=hub.stats_collector.error)
    if hub.router is None:
        router_status = t(lang, "health.off")
    elif hub.router.ok:
        router_status = t(lang, "health.ok")
    else:
        router_status = t(lang, "health.error", error=hub.router.error)
    return JSONResponse(
        {
            "status": "ok" if hub.state.source_ok else "degraded",
            "mode": hub.state.mode,
            "configured_mode": get_settings().panorama_mode,
            "hint": hub.state.hint,
            "host": host_status,
            "host_url": hub.host_url,
            "nodes": len(hub.state.nodes),
            "edges": len(hub.state.edges),
            "clients": len(hub.clients),
            "lang": normalize_lang(hub.state.lang),
            "source_error": hub.state.source_error,
            "container_stats": container_stats,
            "router": router_status,
        }
    )


@app.get("/api/state")
async def api_state() -> JSONResponse:
    """Aktueller Scene State als JSON - praktisch zum Debuggen mit curl/jq.
    Zaehlt wie ein kurzer Besuch: nach einer Pause wird erst frisch abgefragt."""
    await hub.ensure_fresh()
    return JSONResponse(content=hub.state.model_dump(mode="json"))


@app.post("/api/router-login")
async def router_login(request: Request) -> JSONResponse:
    """Password for the router, typed into the web UI. Never stored or logged."""
    global _login_blocked_until
    headers = request.headers
    # JSON only and same origin, so a foreign web page cannot submit it.
    if not headers.get("content-type", "").startswith("application/json") or not \
            guard.origin_allowed(headers.get("origin"), headers.get("host")):
        return JSONResponse({"ok": False}, status_code=403)
    if not hub.router_login_needed:
        return JSONResponse({"ok": False}, status_code=409)
    if time.monotonic() < _login_blocked_until:
        return JSONResponse({"ok": False}, status_code=429)
    try:
        password = str((await request.json())["password"])
    except (ValueError, KeyError, TypeError):
        return JSONResponse({"ok": False}, status_code=400)
    if not password:
        return JSONResponse({"ok": False}, status_code=400)
    _login_blocked_until = time.monotonic() + LOGIN_COOLDOWN_SECONDS
    ok = await hub.router_login(password)
    return JSONResponse({"ok": ok}, status_code=200 if ok else 401)


@app.post("/api/node-group")
async def node_group(request: Request) -> JSONResponse:
    """Move one node into another group (empty group = automatic again)."""
    headers = request.headers
    if not headers.get("content-type", "").startswith("application/json") or not \
            guard.origin_allowed(headers.get("origin"), headers.get("host")):
        return JSONResponse({"ok": False}, status_code=403)
    try:
        body = await request.json()
        node_id, group = str(body["id"]), str(body["group"])
    except (ValueError, KeyError, TypeError):
        return JSONResponse({"ok": False}, status_code=400)
    node = next((n for n in hub.state.nodes if n.id == node_id and n.key), None)
    if node is None:
        return JSONResponse({"ok": False}, status_code=404)
    if group and group not in {g.id for g in hub.state.groups}:
        return JSONResponse({"ok": False}, status_code=400)
    try:
        await hub.set_group(node.key, group)
    except OSError as exc:
        log.warning("Could not save the group choice: %s", exc)
        return JSONResponse({"ok": False}, status_code=507)
    return JSONResponse({"ok": True})


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    try:
        await hub.register(ws)
        while True:
            # Wir erwarten keine Nachrichten vom Client; das hier haelt die
            # Verbindung offen und erkennt das Schliessen.
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister(ws)


def _asset_version() -> str:
    """Kurzer Hash ueber alle eigenen Frontend-Dateien - aendert sich mit
    jedem Update und erzwingt so frische CSS/JS-URLs im Browser."""
    h = hashlib.sha1()
    for f in sorted(FRONTEND.glob("**/*")):
        if f.is_file() and "vendor" not in f.parts:
            h.update(f.read_bytes())
    return h.hexdigest()[:10]


@app.get("/")
async def index() -> HTMLResponse:
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace("__V__", ASSET_VERSION))


@app.get("/index.html")
async def index_html() -> HTMLResponse:
    return await index()


ASSET_VERSION = _asset_version() if FRONTEND.exists() else "dev"

if FRONTEND.exists():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
