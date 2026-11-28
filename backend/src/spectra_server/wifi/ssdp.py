"""SSDP (UPnP discovery): listen to NOTIFY announcements and send an occasional M-SEARCH.

Only the announcement headers are used (SERVER, NT/ST, USN). Spectra does not fetch the device
description XML from LOCATION, because that would mean connecting to the device.
"""
from __future__ import annotations

import asyncio
import logging
import socket
import struct

from .. import categories
from . import Observation

log = logging.getLogger("spectra.ssdp")

GROUP = "239.255.255.250"
PORT = 1900
SEARCH = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\n"
          "ST: ssdp:all\r\nUSER-AGENT: Spectra/0.3 UPnP/1.1\r\n\r\n").encode()


def parse(data: bytes) -> dict | None:
    try:
        text = data[:4096].decode("utf-8", "replace")
    except Exception:
        return None
    lines = text.split("\r\n")
    start = lines[0].upper()
    if start.startswith("NOTIFY"):
        kind = "notify"
    elif start.startswith("HTTP/1.1 200"):
        kind = "response"
    elif start.startswith("M-SEARCH"):
        kind = "search"
    else:
        return None
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()[:200]
    return {"kind": kind, "headers": headers}


def summarize(headers: dict) -> dict:
    server = headers.get("server") or headers.get("user-agent")
    target = headers.get("nt") or headers.get("st") or ""
    low = f"{server or ''} {target}".lower()
    if "internetgatewaydevice" in low or "wanipconnection" in low:
        category = "router"
    elif "sonos" in low:
        category = "speaker"
    elif "dial" in low or "roku" in low or "mediarenderer" in low:
        category = "tv"
    elif "printer" in low:
        category = "printer"
    elif "mediaserver" in low or "synology" in low:
        category = "storage"
    else:
        category = categories.from_name(server)
    usn = headers.get("usn", "")
    uuid = usn.split("::")[0][5:] if usn.lower().startswith("uuid:") else None
    product = None
    if server:
        # "Linux/4.9 UPnP/1.0 Sonos/80.1 (ZPS27)" -> "Sonos/80.1 (ZPS27)"
        parts = [p for p in server.split() if "upnp/" not in p.lower() and not p.lower().startswith(("linux", "os/"))]
        product = " ".join(parts)[:64] or None
    return {"server": server, "target": target[:120], "uuid": uuid, "category": category, "product": product}


class _Proto(asyncio.DatagramProtocol):
    def __init__(self, hub):
        self.hub = hub

    def datagram_received(self, data: bytes, addr) -> None:
        msg = parse(data)
        if not msg:
            return
        ip = addr[0]
        if msg["kind"] == "search":
            self.hub.note_chatter_ip(ip, 0.5)  # a phone or TV app looking for devices
            return
        s = summarize(msg["headers"])
        meta = {k: s[k] for k in ("server", "uuid") if s.get(k)}
        self.hub.wifi_seen(Observation("ssdp", ip=ip, name=s["product"], category=s["category"], meta=meta,
                                       services=["ssdp"], chatter=0.5))


def _listen_socket(iface_ip: str) -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass
    s.bind(("", PORT))
    mreq = struct.pack("4s4s", socket.inet_aton(GROUP), socket.inet_aton(iface_ip))
    s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    s.setblocking(False)
    return s


def _search_socket(iface_ip: str) -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(iface_ip))
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    s.bind((iface_ip, 0))
    s.setblocking(False)
    return s


async def run(settings, hub, iface) -> None:
    loop = asyncio.get_running_loop()
    try:
        listen = _listen_socket(iface.ip)
        search = _search_socket(iface.ip)
    except OSError as exc:
        hub.set_status("ssdp", "error", f"can't open SSDP sockets: {exc}")
        return
    t1, _ = await loop.create_datagram_endpoint(lambda: _Proto(hub), sock=listen)
    t2, _ = await loop.create_datagram_endpoint(lambda: _Proto(hub), sock=search)
    try:
        while True:
            if hub.home_ok:
                t2.sendto(SEARCH, (GROUP, PORT))
                hub.set_status("ssdp", "ok", f"listening on {iface.name}, searching every {settings.ssdp_search_s:.0f} s")
            else:
                hub.set_status("ssdp", "paused", "search paused: gateway changed")
            await asyncio.sleep(settings.ssdp_search_s)
    finally:
        t1.close()
        t2.close()
