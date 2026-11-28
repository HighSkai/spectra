"""Which interface is on your home network, and the checks that keep scanning on it.

Scanning sources (ARP sweep, DHCP listening, mDNS, SSDP) only run when SPECTRA_SUBNET names your
home network AND this machine has an address inside it. On top of that, the gateway's MAC address is
remembered the first time it is seen (or set with SPECTRA_GATEWAY_MAC); if it ever changes, active
probing pauses, because that usually means the machine is on somebody else's network.
"""
from __future__ import annotations

import ipaddress
import socket
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

SIOCGIFADDR = 0x8915
SIOCGIFNETMASK = 0x891B
MAX_SWEEP_HOSTS = 1024


@dataclass
class Interface:
    name: str
    ip: str
    network: ipaddress.IPv4Network
    mac: str | None


def linux_interfaces() -> list[Interface]:
    if not sys.platform.startswith("linux"):
        return []
    import fcntl

    out = []
    for path in sorted(Path("/sys/class/net").iterdir()):
        name = path.name
        if name == "lo":
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                packed = struct.pack("256s", name.encode()[:15])
                ip = socket.inet_ntoa(fcntl.ioctl(s.fileno(), SIOCGIFADDR, packed)[20:24])
                mask = socket.inet_ntoa(fcntl.ioctl(s.fileno(), SIOCGIFNETMASK, packed)[20:24])
        except OSError:
            continue
        try:
            mac = (path / "address").read_text().strip().lower()
        except OSError:
            mac = None
        out.append(Interface(name, ip, ipaddress.ip_network(f"{ip}/{mask}", strict=False), mac))
    return out


def default_gateway() -> str | None:
    """IPv4 default gateway from /proc/net/route (Linux)."""
    try:
        lines = Path("/proc/net/route").read_text().splitlines()[1:]
    except OSError:
        return None
    for line in lines:
        f = line.split()
        if len(f) >= 3 and f[1] == "00000000" and int(f[3], 16) & 0x2:
            return socket.inet_ntoa(struct.pack("<L", int(f[2], 16)))
    return None


def find_home_interface(subnet: str | None, wanted: str | None = None,
                        interfaces: list[Interface] | None = None) -> tuple[Interface | None, str]:
    if not subnet:
        return None, "set SPECTRA_SUBNET to your home network (for example 192.168.1.0/24) to turn discovery on"
    net = ipaddress.ip_network(subnet, strict=False)
    if interfaces is None:
        if not sys.platform.startswith("linux"):
            return None, "LAN discovery runs on Linux (the EliteBook's Docker container)"
        interfaces = linux_interfaces()
    for iface in interfaces:
        if wanted and iface.name != wanted:
            continue
        if ipaddress.ip_address(iface.ip) in net:
            return iface, f"{iface.name} {iface.ip} in {net}"
    return None, f"this machine has no address in {net}: not on your home network?"


def sweep_targets(iface: Interface, subnet: str) -> list[str]:
    """Addresses to ARP: the home subnet, minus our own address, capped at MAX_SWEEP_HOSTS."""
    net = ipaddress.ip_network(subnet, strict=False)
    if net.num_addresses - 2 > MAX_SWEEP_HOSTS:
        raise ValueError(f"{net} has more than {MAX_SWEEP_HOSTS} addresses; use a /22 or smaller")
    return [str(h) for h in net.hosts() if str(h) != iface.ip]


def in_subnet(ip: str | None, subnet: str | None) -> bool:
    if not ip:
        return False
    if not subnet:
        return True
    try:
        return ipaddress.ip_address(ip) in ipaddress.ip_network(subnet, strict=False)
    except ValueError:
        return False


def is_allowed_client(ip: str, networks: list) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return any(addr in n for n in networks if n.version == addr.version)
