import json

import pytest
from fastapi.testclient import TestClient

from spectra_server.app import create_app
from spectra_server.wifi import Observation

LAN = ("192.168.1.50", 50000)


@pytest.fixture
def app(settings):
    return create_app(settings, run_sources=False)


def client(app, addr=LAN, **kw):
    return TestClient(app, client=addr, base_url="http://spectra.lan:8420", **kw)


def paired(app):
    c = client(app)
    assert c.post("/api/pair", json={"key": "test-pairing-key-123"}).status_code == 200
    return c


def test_lan_only_and_hosts(app):
    with client(app, addr=("8.8.8.8", 1234)) as c:
        assert c.get("/api/health").status_code == 403
    with client(app, addr=("100.101.102.103", 1234)) as c:  # Tailscale / VPN range
        assert c.get("/api/health").status_code == 200
    with client(app) as c:
        assert c.get("/api/health", headers={"host": "evil.example.com"}).status_code == 421
        assert c.get("/api/health", headers={"host": "192.168.1.5:8420"}).status_code == 200


def test_pairing(app):
    with client(app) as c:
        assert c.get("/api/session").json()["paired"] is False
        assert c.get("/api/devices").status_code == 401
        assert c.get("/scenes/demo/scene.json").status_code == 401
        assert c.post("/api/pair", json={"key": "nope"}).status_code == 403
        r = c.post("/api/pair", json={"key": "test-pairing-key-123"})
        assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower()
        assert c.get("/api/session").json()["paired"] is True
        assert c.get("/api/devices").status_code == 200
    with client(app) as c:
        assert c.get("/api/devices", headers={"authorization": "Bearer test-pairing-key-123"}).status_code == 200
    with client(app, addr=("192.168.1.66", 1)) as c:
        for _ in range(10):
            c.post("/api/pair", json={"key": "guess"})
        assert c.post("/api/pair", json={"key": "test-pairing-key-123"}).status_code == 429


def test_scenes_contract(app, scenes):
    with paired(app) as c:
        assert c.get("/api/scenes").json() == [{"name": "demo", "title": "demo"}]
        r = c.get("/scenes/demo/scene.json")
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
        assert c.get("/scenes/demo/mesh.glb").headers["content-type"] == "model/gltf-binary"
        assert c.get("/scenes/demo/..%2Fraw%2Fsecret.ply").status_code in (403, 404)
        assert c.get("/scenes/..%2Fdemo/raw/secret.ply").status_code in (403, 404)
        assert c.get("/scenes/demo/missing.glb").status_code == 404
        rooms = [{"id": "r1", "name": "Den", "floor": 0, "polygon": [[0, 0], [2, 0], [2, 2]]}]
        assert c.put("/api/scenes/demo/rooms", json={"rooms": rooms, "floors": [{"id": 0, "name": "Downstairs"}]}
                     ).status_code == 200
        saved = json.loads((scenes / "demo" / "web" / "scene.json").read_text())
        assert saved["rooms"][0]["name"] == "Den" and saved["floors"][0]["name"] == "Downstairs"
        assert app.state.hub.room_names == {"r1": "Den"}
        bad = [{"id": "r1", "name": "Den", "floor": 0, "polygon": [[0, 0], [2, 0]]}]
        assert c.put("/api/scenes/demo/rooms", json={"rooms": bad}).status_code == 400
        assert c.put("/api/scenes/nope/rooms", json={"rooms": rooms}).status_code == 404


def test_devices_api_and_live(app):
    hub = app.state.hub
    hub.oui.prefixes["f0ee7a"] = "Apple"
    with paired(app) as c:
        dev = hub.wifi_seen(Observation("arp", mac="f0:ee:7a:00:00:01", ip="192.168.1.61"))
        listed = c.get("/api/devices").json()
        assert listed[0]["id"] == dev.id and listed[0]["vendor"] == "Apple"
        r = c.patch(f"/api/devices/{dev.id}", json={"name": "My phone", "owner": "mine"})
        assert r.json()["name"] == "My phone" and r.json()["owner"] == "mine"
        assert c.patch(f"/api/devices/{dev.id}", json={"owner": "boss"}).status_code == 400
        r = c.put(f"/api/devices/{dev.id}/pin", json={"x": 2.0, "z": 1.0, "floor": 0})
        assert r.json()["position"]["method"] == "pin" and r.json()["position"]["roomName"] == "Living room"
        assert c.put(f"/api/devices/{dev.id}/pin", json={"x": 2.0, "z": 1.0, "floor": 9}).status_code == 400
        assert c.delete(f"/api/devices/{dev.id}/pin").json()["pin"] is None
        assert c.post(f"/api/devices/{dev.id}/block").status_code == 400  # Sinkhole isn't set up
        hist = c.get(f"/api/devices/{dev.id}/history?hours=1").json()
        assert {e["type"] for e in hist["events"]} >= {"pinned", "unpinned"}
        assert "tracks" in c.get("/api/timeline?hours=2").json()
        assert c.get("/api/devices/wifi:nope").status_code == 404

        hub.ensure_node("kitchen", hub.clock())
        r = c.patch("/api/nodes/kitchen", json={"name": "Kitchen node", "position": {"x": -5.6, "z": -3.6, "floor": 0}})
        assert r.status_code == 200 and r.json()["position"]["x"] == -5.6
        assert c.patch("/api/nodes/kitchen", json={"position": {"x": "left"}}).status_code == 400

        # The test client always opens ws://testserver, so the pairing cookie is passed by hand.
        cookie = f"spectra_session={app.state.access.token}"
        with c.websocket_connect("/api/live", headers={"origin": "http://testserver", "cookie": cookie}) as ws:
            hello = ws.receive_json()
            assert hello["t"] == "hello" and hello["devices"][0]["name"] == "My phone"
            hub.wifi_seen(Observation("mdns", mac="f0:ee:7a:00:00:01", ip="192.168.1.61", name="iPhone",
                                      name_key="mdns_fn"))
            hub.flush_live()
            msg = ws.receive_json()
            assert msg["t"] == "devices" and msg["devices"][0]["names"]["mdns_fn"] == "iPhone"

        assert c.delete(f"/api/devices/{dev.id}").status_code == 204
        assert c.get("/api/devices").json() == []


def test_websocket_rules(app):
    from starlette.websockets import WebSocketDisconnect

    with client(app) as c:
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/api/live") as ws:  # not paired
                ws.receive_json()
    with paired(app) as c:
        with pytest.raises(WebSocketDisconnect):
            cookie = f"spectra_session={app.state.access.token}"
            with c.websocket_connect("/api/live", headers={"origin": "http://evil.example.com", "cookie": cookie}) as ws:
                ws.receive_json()


def test_netpulse_webhook_secret(app, settings):
    secret = app.state.webhook_secret
    with client(app) as c:  # the webhook is authenticated by its secret, not by pairing
        assert c.post("/api/integrations/netpulse/wrong", json={}).status_code == 404
        assert c.post(f"/api/integrations/netpulse/{secret}", json={"source": "netpulse"}).status_code == 503
