import asyncio
import json
from http import HTTPStatus

import httpx
import pytest

from spectra_server.integrations import netpulse as np_mod
from spectra_server.integrations.sinkhole import Sinkhole, http_url, stream_url
from spectra_server.wifi import Observation

CSV = ("﻿name,host,type,group,location,vendor,model,mac,tags,notes,check,port,interval,paused\r\n"
       "Router,192.168.1.1,router,,Hall,Sagemcom,F@st 5670,58:1D:D8:3E:10:01,,,icmp,,30,\r\n"
       "Cloudflare,1.1.1.1,service,,,,,,,,icmp,,30,\r\n"
       "'=SUM(A1),192.168.1.40,printer,,Study,HP,,,,,icmp,,30,\r\n"
       "nas,nas.lan,nas,,,Synology,,90:09:D0:00:00:10,,,tcp,445,60,\r\n")


def test_netpulse_csv_rows():
    rows = np_mod.parse_csv(CSV)
    assert rows[2]["name"] == "=SUM(A1)"  # NetPulse's formula guard is undone
    obs = np_mod.observations(rows, "192.168.1.0/24")
    assert [o.name for o in obs] == ["Router", "=SUM(A1)", "nas"]  # the online service is skipped
    router = obs[0]
    assert router.mac == "58:1d:d8:3e:10:01" and router.category == "router" and router.room_hint == "Hall"
    assert router.presence is False
    assert obs[2].ip is None and obs[2].mac == "90:09:d0:00:00:10"  # a host name, matched by MAC


def test_netpulse_webhook_titles():
    one = np_mod.parse_webhook({"source": "netpulse", "event": "opened", "severity": "critical",
                                "title": "Device down: Router (192.168.1.1)", "lines": ["Ping: timeout"]})
    assert one == [{"status": "down", "name": "Router", "host": "192.168.1.1",
                    "title": "Device down: Router (192.168.1.1)"}]
    assert np_mod.parse_webhook({"source": "netpulse", "event": "closed", "title": "Recovered: NAS"})[0]["status"] == "up"
    many = np_mod.parse_webhook({"source": "netpulse", "event": "opened", "severity": "warning",
                                 "title": "3 alerts opened together",
                                 "lines": ["TV (192.168.1.23)", "NAS", "Likely cause: the switch"]})
    assert [(a["name"], a["status"]) for a in many] == [("TV", "degraded"), ("NAS", "degraded")]
    assert np_mod.parse_webhook({"source": "netpulse", "event": "test", "title": "x"}) == []
    with pytest.raises(ValueError):
        np_mod.parse_webhook({"source": "other"})


def fake_netpulse(password="right"):
    """NetPulse's sign-in as seen from outside: a CSRF form, a session cookie, then the CSV."""
    state = {"logins": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login" and request.method == "GET":
            return httpx.Response(200, headers={"set-cookie": "netpulse_csrf=abc; Path=/"},
                                  text='<form><input type="hidden" name="csrf_token" value="tok123"></form>')
        if request.url.path == "/login" and request.method == "POST":
            form = dict(x.split("=", 1) for x in request.content.decode().split("&"))
            if "netpulse_csrf=abc" not in request.headers.get("cookie", "") or form.get("csrf_token") != "tok123":
                return httpx.Response(400, text="Missing or invalid CSRF token")
            if form.get("password") != password:
                return httpx.Response(401, text="wrong")
            state["logins"] += 1
            return httpx.Response(302, headers={"location": "/", "set-cookie": "netpulse_session=s1; Path=/"})
        if request.url.path == "/devices/export.csv":
            if "netpulse_session=s1" not in request.headers.get("cookie", ""):
                return httpx.Response(302, headers={"location": "/login"})
            return httpx.Response(200, headers={"content-type": "text/csv; charset=utf-8"}, text=CSV)
        return httpx.Response(404)

    return httpx.MockTransport(handler), state


def test_netpulse_sync(hub):
    s = hub.settings
    s.netpulse_url, s.netpulse_user, s.netpulse_password, s.subnet = "http://192.168.1.20:5000", "spectra", "right", \
        "192.168.1.0/24"
    transport, state = fake_netpulse()
    np = np_mod.NetPulse(s, hub, transport=transport)
    hub.netpulse = np
    n = asyncio.run(np.sync())
    assert n == 3 and state["logins"] == 1
    router = hub.devices["wifi:58:1d:d8:3e:10:01"]
    assert router.display_name() == "Router" and router.vendor == "Sagemcom" and router.model == "F@st 5670"
    assert router.online is False  # an inventory row is not a sighting
    # The webhook marks the device down, matched by its IP.
    hub.wifi_seen(Observation("arp", mac="58:1d:d8:3e:10:01", ip="192.168.1.1"))
    assert np.handle_webhook({"source": "netpulse", "event": "opened", "severity": "critical",
                              "title": "Device down: Router (192.168.1.1)"}) == 1
    assert router.meta["netpulse"]["status"] == "down"


def test_netpulse_wrong_password(hub):
    s = hub.settings
    s.netpulse_url, s.netpulse_user, s.netpulse_password = "http://192.168.1.20:5000", "spectra", "wrong"
    transport, _ = fake_netpulse(password="right")
    with pytest.raises(np_mod.LoginFailed):
        asyncio.run(np_mod.NetPulse(s, hub, transport=transport).sync())


def test_sinkhole_urls():
    assert stream_url("http://sinkhole.lan/api") == "ws://sinkhole.lan/api/stream"
    assert http_url("wss://dns.lan/api/stream") == "https://dns.lan/api"


def test_sinkhole_protocol(hub, clock):
    """Against a fake Sinkhole backend: snapshot, DNS queries per client, block/unblock commands."""
    import websockets
    from websockets.asyncio.server import serve

    received = []

    async def main():
        async def handler(ws):
            await ws.send(json.dumps([{"t": "query", "q": {"id": i, "client": "tv", "domain": "x.com"}}
                                      for i in range(30)]))
            async for raw in ws:
                received.append(json.loads(raw))
                await ws.send(json.dumps({"t": "client-blocks", "clients": [{"ip": "192.168.1.23"}]}))

        def process_request(connection, request):
            if request.path.startswith("/api/snapshot"):
                body = json.dumps({"clients": [{"id": "tv", "name": "Living Room TV", "ip": "192.168.1.23",
                                                "kind": "tv"}], "recent": []})
                return connection.respond(HTTPStatus.OK, body)
            return None

        async with serve(handler, "127.0.0.1", 0, process_request=process_request) as server:
            port = server.sockets[0].getsockname()[1]
            hub.settings.sinkhole_url = f"http://127.0.0.1:{port}/api"
            hub.wifi_seen(Observation("arp", mac="60:70:6c:8a:22:23", ip="192.168.1.23"))
            sink = Sinkhole(hub.settings, hub)
            hub.sinkhole = sink
            task = asyncio.create_task(sink.run())
            for _ in range(100):
                if sink.connected and hub.rates.get("wifi:60:70:6c:8a:22:23"):
                    break
                await asyncio.sleep(0.05)
            await asyncio.sleep(0.1)
            dev = hub.devices["wifi:60:70:6c:8a:22:23"]
            assert dev.names["sinkhole"] == "Living Room TV" and dev.category == "tv"
            assert hub.rates[dev.id].dns > 20
            await hub.set_blocked(dev.id, True)
            for _ in range(50):
                if received:
                    break
                await asyncio.sleep(0.05)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            return dev

    dev = asyncio.run(main())
    assert received[0]["op"] == "client-block" and received[0]["client"]["ip"] == "192.168.1.23"
    assert received[0]["client"]["id"] == "tv"
    assert dev.blocked is True
    hub.tick_locate()
    assert dev.activity > 0.4  # 30 DNS queries just now
