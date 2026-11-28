"""Wi-Fi/LAN discovery. Every source turns what it hears into Observations for the hub."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Observation:
    source: str  # arp | dhcp | mdns | ssdp | netpulse | sinkhole | sim
    mac: str | None = None
    ip: str | None = None
    name: str | None = None
    name_key: str | None = None  # names[...] key; defaults to the source
    vendor: str | None = None
    model: str | None = None
    category: str | None = None
    room_hint: str | None = None
    services: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)  # merged into device.meta[source]
    chatter: float = 0.0  # how much this counts as the device being active (multicast chatter, DNS queries)
    presence: bool = True  # False for inventory data (NetPulse): it names a device but doesn't mean it's here now
    ts: float | None = None
