"""ARP: read the kernel's neighbour table (passive), and sweep the home subnet with ARP requests.

An ARP request only asks "who has 192.168.1.23?" on your own LAN segment. Nothing connects to the
device and no traffic of anyone else's is read; replies are addressed to this machine.
The sweep needs CAP_NET_RAW (the compose file grants it) and runs on Linux only.
"""
from __future__ import annotations

import asyncio
import logging
import socket
import struct
import sys
import time
from pathlib import Path

from ..netutil import Interface, default_gateway, sweep_targets
from ..oui import normalize_mac
from . import Observation

log = logging.getLogger("spectra.arp")

ETH_P_ARP = 0x0806
BROADCAST = b"\xff" * 6


def parse_proc_arp(text: str) -> list[tuple[str, str, str]]:
    """Complete entries of /proc/net/arp as (ip, mac, interface)."""
    out = []
    for line in text.splitlines()[1:]:
        f = line.split()
        if len(f) < 6:
            continue
        ip, flags, mac, dev = f[0], int(f[2], 16), normalize_mac(f[3]), f[5]
        if flags & 0x2 and mac and mac != "00:00:00:00:00:00":
            out.append((ip, mac, dev))
    return out


def build_request(src_mac: bytes, src_ip: str, target_ip: str) -> bytes:
    eth = BROADCAST + src_mac + struct.pack("!H", ETH_P_ARP)
    arp = struct.pack("!HHBBH6s4s6s4s", 1, 0x0800, 6, 4, 1, src_mac, socket.inet_aton(src_ip), b"\x00" * 6,
                      socket.inet_aton(target_ip))
    return eth + arp


def parse_reply(frame: bytes) -> tuple[str, str] | None:
    if len(frame) < 42 or frame[12:14] != b"\x08\x06":
        return None
    htype, ptype, hlen, plen, op, sha, spa = struct.unpack("!HHBBH6s4s", frame[14:32])
    if htype != 1 or ptype != 0x0800 or hlen != 6 or plen != 4 or op != 2:
        return None
    return socket.inet_ntoa(spa), ":".join(f"{b:02x}" for b in sha)


def sweep(iface: Interface, targets: list[str], rate_pps: float = 250.0, wait_s: float = 2.0) -> dict[str, str]:
    """Send one ARP request per target and collect the replies. Blocking: run it in a thread."""
    if not iface.mac:
        raise OSError(f"{iface.name} has no MAC address")
    src_mac = bytes.fromhex(iface.mac.replace(":", ""))
    found: dict[str, str] = {}
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_ARP)) as s:  # type: ignore[attr-defined]
        s.bind((iface.name, ETH_P_ARP))
        s.settimeout(0.01)
        gap = 1.0 / rate_pps

        def drain():
            while True:
                try:
                    frame = s.recv(128)
                except (TimeoutError, BlockingIOError, socket.timeout):
                    return
                reply = parse_reply(frame)
                if reply:
                    found[reply[0]] = reply[1]

        for ip in targets:
            s.send(build_request(src_mac, iface.ip, ip))
            drain()
            time.sleep(gap)
        end = time.monotonic() + wait_s
        while time.monotonic() < end:
            drain()
    return found


async def run(settings, hub, iface: Interface) -> None:
    linux = sys.platform.startswith("linux")
    proc = Path("/proc/net/arp")
    next_sweep = time.monotonic() + 5.0
    sweep_note = ""
    while True:
        now = hub.clock()
        entries = []
        if linux and proc.exists():
            entries = [(ip, mac) for ip, mac, dev in parse_proc_arp(proc.read_text()) if dev == iface.name]
        gateway = default_gateway()
        gw_mac = next((mac for ip, mac in entries if ip == gateway), None)
        hub.check_gateway(gateway, gw_mac)
        for ip, mac in entries:
            hub.wifi_seen(Observation("arp", mac=mac, ip=ip, ts=now))

        if settings.arp_sweep_s > 0 and time.monotonic() >= next_sweep:
            next_sweep = time.monotonic() + settings.arp_sweep_s
            if hub.home_ok:
                try:
                    targets = sweep_targets(iface, settings.subnet)
                    found = await asyncio.to_thread(sweep, iface, targets)
                    now = hub.clock()
                    for ip, mac in found.items():
                        hub.wifi_seen(Observation("arp", mac=mac, ip=ip, meta={"swept": now}, ts=now))
                    sweep_note = f", last sweep answered by {len(found)} of {len(targets)}"
                except PermissionError:
                    sweep_note = ", sweep off: needs CAP_NET_RAW"
                except (OSError, ValueError) as exc:
                    sweep_note = f", sweep failed: {exc}"
            else:
                sweep_note = ", sweep paused (gateway changed)"
        hub.set_status("arp", "ok" if hub.home_ok else "paused",
                       f"{len(entries)} neighbours on {iface.name}{sweep_note}")
        await asyncio.sleep(settings.arp_read_s)
