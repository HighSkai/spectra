"""Sinkhole (DNS blocker): client names, DNS activity per device, and blocking a device.

Spectra speaks Sinkhole's backend protocol (README "Wiring a real DNS backend"):
  GET  {base}/snapshot?profile=<profile>   clients, lists, config, recent queries
  WS   {base}/stream                       server -> DnsEvent(s); client -> {"op": ...} commands

Sinkhole's protocol has no per-device block yet, so Spectra adds two commands, documented in
docs/sinkhole-protocol.md for when the Sinkhole backend is built:
  {"op": "client-block",   "client": {"ip", "mac", "name", "id"}}
  {"op": "client-unblock", "client": {...}}
and understands an optional server event {"t": "client-blocks", "clients": [{"ip": ...}, ...]}.
"""
from __future__ import annotations

import asyncio
import json
import logging
from urllib.parse import urlsplit, urlunsplit

import httpx

log = logging.getLogger("spectra.sinkhole")

KINDS = {"laptop": "computer", "phone": "phone", "tv": "tv", "console": "console", "tablet": "tablet",
         "speaker": "speaker", "camera": "camera", "thermostat": "smart-home", "fridge": "smart-home"}


class NotConnected(Exception):
    pass


def stream_url(base: str) -> str:
    parts = urlsplit(base.rstrip("/"))
    scheme = {"http": "ws", "https": "wss"}.get(parts.scheme, parts.scheme)
    return urlunsplit((scheme, parts.netloc, parts.path + "/stream", "", ""))


def http_url(base: str) -> str:
    parts = urlsplit(base.rstrip("/"))
    scheme = {"ws": "http", "wss": "https"}.get(parts.scheme, parts.scheme)
    path = parts.path[: -len("/stream")] if parts.path.endswith("/stream") else parts.path
    return urlunsplit((scheme, parts.netloc, path, "", ""))


class Sinkhole:
    def __init__(self, settings, hub):
        self.settings = settings
        self.hub = hub
        self.ws = None
        self.clients: dict[str, dict] = {}  # sinkhole client id -> ClientInfo

    @property
    def connected(self) -> bool:
        return self.ws is not None

    def apply_snapshot(self, snap: dict) -> None:
        for c in snap.get("clients", [])[:500]:
            if not isinstance(c, dict) or not c.get("id"):
                continue
            self.clients[str(c["id"])] = c
            if c.get("ip"):
                self.hub.sinkhole_client(str(c["ip"]), c.get("name"), KINDS.get(str(c.get("kind"))), str(c["id"]))
        for q in snap.get("recent", [])[-200:]:
            self._query(q, count=False)

    def _query(self, q: dict, count: bool = True) -> None:
        if not isinstance(q, dict):
            return
        c = self.clients.get(str(q.get("client")))
        ip = c.get("ip") if c else (q.get("client") if isinstance(q.get("client"), str) else None)
        if ip and count:
            self.hub.note_dns_ip(str(ip), 1.0)

    def handle(self, event: dict) -> None:
        t = event.get("t") if isinstance(event, dict) else None
        if t == "query":
            self._query(event.get("q"))
        elif t == "client-blocks":
            ips = {str(c.get("ip")) for c in event.get("clients", []) if isinstance(c, dict) and c.get("ip")}
            self.hub.sinkhole_blocked(ips)

    async def run(self) -> None:
        import websockets

        base = http_url(self.settings.sinkhole_url)
        delay = 2.0
        while True:
            try:
                async with httpx.AsyncClient(timeout=10) as http:
                    r = await http.get(f"{base}/snapshot", params={"profile": self.settings.sinkhole_profile})
                    r.raise_for_status()
                    self.apply_snapshot(r.json())
                async with websockets.connect(stream_url(base), max_size=2 ** 20, open_timeout=10) as ws:
                    self.ws = ws
                    delay = 2.0
                    self.hub.set_status("sinkhole", "ok", f"connected to {base} ({len(self.clients)} clients)")
                    async for raw in ws:
                        try:
                            data = json.loads(raw)
                        except ValueError:
                            continue
                        for event in data if isinstance(data, list) else [data]:
                            self.handle(event)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.hub.set_status("sinkhole", "error", f"can't reach Sinkhole at {base}: {exc}")
            finally:
                self.ws = None
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60.0)

    async def send(self, op: str, device) -> None:
        if self.ws is None:
            raise NotConnected("Sinkhole isn't connected")
        sid = next((k for k, c in self.clients.items() if c.get("ip") and c.get("ip") == device.ip), None)
        client = {"ip": device.ip, "mac": device.mac, "name": device.display_name(), "id": sid}
        await self.ws.send(json.dumps({"op": op, "client": client}))

    async def block(self, device) -> None:
        await self.send("client-block", device)

    async def unblock(self, device) -> None:
        await self.send("client-unblock", device)
