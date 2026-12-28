import asyncio

import httpx
from fastapi.testclient import TestClient

from app import main, scene
from app.assignments import Assignments
from app.collectors.asus import AsusClient
from app.collectors.router import NetClient, RouterSnapshot
from app.models import HostSnapshot
from app.scene import build_scene

LIST = (
    '{"get_clientlist":{"AA":{"name":"tv","nickName":"Lounge TV","ip":"192.168.1.5",'
    '"isOnline":"1","isWL":"2"},"BB":{"name":"off","isOnline":"0"},"maclist":["AA","BB"]},'
    '"get_clientlist_from_json_database":{}}'
)


def _run(handler, times=1):
    async def run():
        client = AsusClient("http://router", "u", "p", transport=httpx.MockTransport(handler))
        try:
            return [await client.fetch() for _ in range(times)]
        finally:
            await client.aclose()

    return asyncio.run(run())


def _router(answers):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/login.cgi":
            return httpx.Response(200, json={"asus_token": "t"})
        assert request.headers["cookie"] == "asus_token=t"
        return httpx.Response(200, text=answers.pop(0))

    return handler, calls


def test_online_clients_only_and_token_is_reused():
    handler, calls = _router([LIST, LIST])
    first, second = _run(handler, times=2)
    assert [(c.name, c.mac, c.interface) for c in first] == [("Lounge TV", "AA", "Wi-Fi")]
    assert second == first
    assert calls.count("/login.cgi") == 1


def test_expired_session_signs_in_again():
    handler, calls = _router(['{"error_status":"2"}', LIST])
    assert len(_run(handler)[0]) == 1
    assert calls.count("/login.cgi") == 2


def test_refused_login_is_not_retried():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(200, json={"error_status": "3"})

    assert _run(handler, times=3) == [None, None, None]
    assert len(calls) == 1


def test_password_from_the_web_ui():
    handler, calls = _router([LIST])

    async def run():
        client = AsusClient("http://router", "u", "", transport=httpx.MockTransport(handler))
        assert client.needs_password
        assert await client.fetch() is None
        assert not calls
        assert await client.login("p")
        assert not client.needs_password
        assert len(await client.fetch()) == 1
        await client.aclose()

    asyncio.run(run())


def test_login_endpoint_rejects_foreign_pages_and_throttles(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    async def refuse(password):
        return False

    monkeypatch.setattr(type(main.hub), "router_login_needed", property(lambda self: True))
    monkeypatch.setattr(main.hub, "router_login", refuse)
    monkeypatch.setattr(main, "_login_blocked_until", 0.0)
    web = TestClient(main.app, base_url="http://127.0.0.1")

    def post(**headers):
        return web.post("/api/router-login", json={"password": "x"}, headers=headers).status_code

    assert post(origin="http://evil.example") == 403
    assert post() == 401
    assert post() == 429


LAN = [NetClient(name="tv", ip="192.168.1.5", mac="aa"),
       NetClient(name="tower", ip="192.168.1.2", mac="cc")]


def test_scene_without_tr064_router_has_lan_node_and_no_internet():
    state = build_scene(HostSnapshot(ok=True), lan=LAN, host_ip="192.168.1.2")
    nodes = {n.id: n for n in state.nodes}
    assert nodes["router"].label == "LAN"
    assert "internet" not in nodes
    assert "net:aa" in nodes and "net:cc" not in nodes
    assert all(e.source in nodes and e.target in nodes for e in state.edges)


def test_scene_with_tr064_router_uses_lan_devices():
    router = RouterSnapshot(connected=True, clients=[NetClient(name="stale", mac="zz")])
    ids = {n.id for n in build_scene(HostSnapshot(ok=True), router=router, lan=LAN).nodes}
    assert {"internet", "router", "net:aa"} <= ids
    assert "net:zz" not in ids


def test_router_device_type_picks_the_group():
    listed = (
        '{"get_clientlist":{"AA":{"name":"tv","type":"23","isOnline":"1"},'
        '"BB":{"name":"cam","type":"0","isOnline":"1"},"CC":{"name":"odd","isOnline":"1"}},'
        '"get_clientlist_from_json_database":{"BB":{"type":"5"}}}'
    )
    handler, _ = _router([listed])
    lan = _run(handler)[0]
    state = build_scene(HostSnapshot(), mode="demo", lan=lan)
    groups = {n.label: n.group for n in state.nodes if n.kind == "client"}
    assert groups == {"tv": "tv", "cam": "cameras", "odd": "clients"}
    # The details panel shows the code, so a wrong group can be traced.
    status = {n.label: n.status for n in state.nodes if n.kind == "client"}
    assert status["tv"].endswith(" - type 23")


def test_own_device_assignment_beats_the_router_type(monkeypatch):
    cfg = {**scene.get_config(), "devices": {"10.0.0.7": "tv", "homeassistant": "vm"}}
    monkeypatch.setattr(scene, "get_config", lambda: cfg)
    lan = [
        NetClient(name="box", ip="10.0.0.7", mac="a", type=34),
        NetClient(name="Home-Assistant", ip="10.0.0.8", mac="b", type=34),
        NetClient(name="pc", ip="10.0.0.9", mac="c", type=34),
    ]
    state = build_scene(HostSnapshot(), mode="demo", lan=lan)
    groups = {n.label: n.group for n in state.nodes if n.kind == "client"}
    assert groups == {"box": "tv", "Home-Assistant": "vm", "pc": "computers"}


def test_group_picked_in_the_ui_is_saved_and_applied(tmp_path, monkeypatch):
    monkeypatch.setattr(main.hub, "assignments", Assignments(tmp_path / "g.json"))
    lan = [NetClient(name="box", ip="10.0.0.7", mac="a", type=60)]
    monkeypatch.setattr(main.hub, "lan", lan)
    main.hub._rebuild()
    node = next(n for n in main.hub.state.nodes if n.kind == "client")
    assert (node.group, node.chosen) == ("smartlights", "")

    web = TestClient(main.app, base_url="http://localhost")

    def post(group, **kw):
        return web.post("/api/node-group", json={"id": node.id, "group": group}, **kw)

    assert post("tv", headers={"Origin": "http://evil.example"}).status_code == 403
    assert post("nonsense").status_code == 400
    assert post("tv").status_code == 200
    assert Assignments(tmp_path / "g.json").groups == {node.id: "tv"}
    assert next(n for n in main.hub.state.nodes if n.id == node.id).group == "tv"
    assert post("").status_code == 200
    assert Assignments(tmp_path / "g.json").groups == {}

    monkeypatch.setattr(main.hub.assignments, "path", tmp_path / "missing" / "g.json")
    assert post("tv").status_code == 507
