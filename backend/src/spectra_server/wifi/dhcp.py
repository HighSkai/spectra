"""Listen for the DHCP broadcasts devices send when they join (DISCOVER/REQUEST/INFORM).

These packets are broadcast to every host on the LAN, so this is ordinary listening, not capture:
nothing is put in promiscuous mode and nothing unicast is read. Spectra never answers them.
A consumer router has no lease API, so this is where hostnames and device classes come from.
"""
from __future__ import annotations

import asyncio
import logging
import socket
import struct

from .. import categories
from ..netutil import in_subnet
from . import Observation

log = logging.getLogger("spectra.dhcp")

MAGIC = b"\x63\x82\x53\x63"
TYPES = {1: "discover", 3: "request", 4: "decline", 7: "release", 8: "inform"}


def parse(data: bytes) -> dict | None:
    if len(data) < 240 or data[0] != 1 or data[1] != 1 or data[2] != 6 or data[236:240] != MAGIC:
        return None
    ciaddr = socket.inet_ntoa(data[12:16])
    mac = ":".join(f"{b:02x}" for b in data[28:34])
    opts: dict[int, bytes] = {}
    i = 240
    while i < len(data):
        code = data[i]
        if code == 255:
            break
        if code == 0:
            i += 1
            continue
        if i + 1 >= len(data):
            break
        length = data[i + 1]
        opts[code] = data[i + 2:i + 2 + length]
        i += 2 + length
    msg = TYPES.get(opts.get(53, b"\x00")[0]) if opts.get(53) else None
    if msg is None:
        return None

    def text(code: int) -> str | None:
        raw = opts.get(code)
        if not raw:
            return None
        value = raw.decode("utf-8", "replace").strip("\x00").strip()
        return value[:64] or None

    fqdn = None
    if 81 in opts and len(opts[81]) > 3:
        fqdn = opts[81][3:].decode("utf-8", "replace").strip("\x00").strip()[:64] or None
    requested = socket.inet_ntoa(opts[50]) if len(opts.get(50, b"")) == 4 else None
    ip = requested or (ciaddr if ciaddr != "0.0.0.0" else None)
    return {
        "mac": mac, "type": msg, "ip": ip, "hostname": text(12) or fqdn, "vendor_class": text(60),
        "prl": ",".join(str(b) for b in opts.get(55, b"")) or None,
    }


def category_for(info: dict) -> str | None:
    vc = (info.get("vendor_class") or "").lower()
    if vc.startswith("android-dhcp"):
        return "phone"
    if vc.startswith("msft"):
        return "computer"
    if vc.startswith("udhcp"):
        return "iot"
    return categories.from_name(info.get("hostname"))


class _Listener(asyncio.DatagramProtocol):
    def __init__(self, settings, hub):
        self.settings, self.hub = settings, hub

    def datagram_received(self, data: bytes, addr) -> None:
        info = parse(data)
        if not info or info["type"] in ("release", "decline"):
            return
        ip = info["ip"] if in_subnet(info["ip"], self.settings.subnet) else None
        self.hub.wifi_seen(Observation(
            "dhcp", mac=info["mac"], ip=ip, name=info["hostname"], category=category_for(info),
            meta={k: info[k] for k in ("hostname", "vendor_class", "prl", "type") if info.get(k)}, chatter=3.0,
        ))


async def run(settings, hub) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        sock.bind(("0.0.0.0", 67))
    except OSError as exc:
        sock.close()
        hub.set_status("dhcp", "error", f"can't listen on UDP 67 ({exc.strerror or exc}); is a DHCP server running here?")
        return
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(lambda: _Listener(settings, hub), sock=sock)
    hub.set_status("dhcp", "ok", "listening for DHCP broadcasts on UDP 67")
    try:
        await asyncio.Event().wait()
    finally:
        transport.close()
