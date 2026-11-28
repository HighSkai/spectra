"""A simulated home for development (SPECTRA_SIM=1): ESPresense nodes, BLE devices that move,
and Wi-Fi devices that announce themselves, all fed through the same parsers as real data.

Nothing here touches a real network. It is built for the demo scene (12 x 8 m, two floors).
"""
from __future__ import annotations

import asyncio
import json
import math
import random
from dataclasses import dataclass, field

from .ble.espresense import parse
from .wifi import Observation

NODES = {  # id: (x, y, z, floor, rssi bias dB)
    "living_room": (5.6, 1.2, 3.6, 0, 2.0),
    "kitchen": (-5.6, 1.2, -3.6, 0, -3.0),
    "hall": (-1.4, 1.2, 3.6, 0, 0.0),
    "bedroom": (5.6, 4.2, -3.6, 1, 1.0),
    "study": (-5.6, 4.2, -3.0, 1, -2.0),
}
NODE_IPS = {n: f"192.168.1.{101 + i}" for i, n in enumerate(NODES)}

# (x, z, floor, pause seconds) - a loop through the house, up the stairs and back.
PHONE_PATH = [
    (3.5, -2.0, 0, 20), (3.0, 2.5, 0, 0), (0.5, 2.0, 0, 0), (-2.5, 2.0, 0, 8), (-3.0, -2.0, 0, 25),
    (-2.5, 1.5, 0, 0), (-3.2, 3.3, 0, 0), (-5.6, 3.3, 1, 0), (-3.0, 0.0, 1, 15), (0.8, 0.0, 1, 0),
    (3.5, -1.0, 1, 30), (3.5, 2.5, 1, 0), (0.5, 1.5, 1, 0), (-5.6, 3.3, 1, 0), (-3.2, 3.3, 0, 0), (0.5, 2.0, 0, 0),
]
ROOMS = {  # coarse room id for the wall penalty: (floor, x0, x1, z0, z1)
    "living": (0, -1, 6, -4, 4), "kitchen": (0, -6, -1, -4, 0), "hall": (0, -6, -1, 0, 4),
    "bedroom": (1, 1, 6, -4, 4), "study": (1, -6, 1, -4, 4),
}
NODE_ROOMS = {"living_room": "living", "kitchen": "kitchen", "hall": "hall", "bedroom": "bedroom", "study": "study"}


def room_of(x: float, z: float, floor: int) -> str | None:
    for name, (f, x0, x1, z0, z1) in ROOMS.items():
        if f == floor and x0 <= x <= x1 and z0 <= z <= z1:
            return name
    return None


@dataclass
class Walker:
    path: list[tuple]
    speed: float = 1.1
    t0: float = 0.0
    segments: list[tuple] = field(default_factory=list)
    period: float = 0.0

    def __post_init__(self):
        t = 0.0
        for i, (x, z, f, pause) in enumerate(self.path):
            nx, nz, nf, _ = self.path[(i + 1) % len(self.path)]
            if pause:
                self.segments.append((t, t + pause, (x, z, f), (x, z, f)))
                t += pause
            dist = math.hypot(nx - x, nz - z)
            dur = max(dist / self.speed, 0.5)
            self.segments.append((t, t + dur, (x, z, f), (nx, nz, nf)))
            t += dur
        self.period = t

    def at(self, t: float) -> tuple[float, float, float, int]:
        """(x, y, z, floor) at time t: floors blend over a stair segment."""
        u = (t - self.t0) % self.period
        for start, end, a, b in self.segments:
            if start <= u <= end:
                k = (u - start) / max(end - start, 1e-6)
                x = a[0] + (b[0] - a[0]) * k
                z = a[1] + (b[1] - a[1]) * k
                y = (a[2] + (b[2] - a[2]) * k) * 3.0
                return x, y + 1.0, z, 1 if y > 1.5 else 0
        x, z, f, _ = self.path[0]
        return x, f * 3.0 + 1.0, z, f


@dataclass
class BleSim:
    id: str
    tx: float  # true power at 1 m
    report1m: float | None  # what ESPresense would report as rssi@1m
    where: object  # callable t -> (x, y, z, floor) or None when absent
    name: str | None = None
    start: float = 0.0
    mac: str = ""


@dataclass
class Radio:
    """How the simulated house treats Bluetooth. The defaults are deliberately unkind: real walls, a
    concrete slab, uncalibrated nodes and a path-loss exponent that differs from the locator's guess."""
    exponent: float = 2.7
    wall_db: float = 6.0
    slab_db: float = 15.0
    bias: bool = True
    noise_db: float = 2.5


IDEAL = Radio(exponent=3.0, wall_db=0.0, slab_db=12.0, bias=False, noise_db=2.5)


def _rssi(rng: random.Random, dev: BleSim, pos, node_id: str, radio: Radio = Radio()) -> float | None:
    nx, ny, nz, nfloor, bias = NODES[node_id]
    x, y, z, floor = pos
    d = max(math.dist((x, y, z), (nx, ny, nz)), 0.3)
    rssi = dev.tx - 10 * radio.exponent * math.log10(d) + (bias if radio.bias else 0.0) + rng.gauss(0, radio.noise_db)
    if room_of(x, z, floor) != NODE_ROOMS[node_id]:
        rssi -= radio.wall_db
    rssi -= radio.slab_db * abs(floor - nfloor)
    if rssi < -96 or d > 15:
        return None
    return round(rssi, 1)


class Simulation:
    """The simulated home. step(t) advances it to time t; run() calls it four times a second."""

    def __init__(self, hub, now0: float, seed: int = 7, radio: Radio | None = None):
        self.hub = hub
        self.radio = radio or Radio()
        self.now0 = now0
        self.rng = random.Random(seed)
        self.phone = Walker(PHONE_PATH, t0=now0)

        def watch_at(t):
            x, y, z, f = self.phone.at(t)
            return x + 0.25, y - 0.1, z + 0.1, f

        def passerby(t):
            u = (t - now0) % 240.0
            if u > 30:
                return None
            return -12 + u * 0.8, 1.2, -7.5, 0

        self.ble = [
            BleSim("irk:6a3e5c0f9b2d4e17a8c1f0e2d3b4a596", -59, -59, self.phone.at, mac="5c3a91be22f1"),
            BleSim("apple:1005:9-26", -62, None, watch_at, mac="7f02c5e1a9d3"),
            BleSim("iBeacon:e2c56db5-dffb-48d2-b060-d0f5a71096e0-1-7", -59, -59, lambda t: (-4.8, 1.0, -0.8, 0),
                   mac="c2a1b3d4e5f6"),
            BleSim("tile:d6f1c2a3b4e5", -66, -66, lambda t: (-2.0, 0.9, 3.0, 0), mac="d6f1c2a3b4e5"),
            BleSim("msft:cdp:0109", -60, None, lambda t: (-3.5, 3.8, -2.5, 1), mac="4e9a2b7c1d0f"),
            BleSim("apple:1007:11-4", -59, None, passerby, mac="6d11a7c3e9f0"),
            BleSim("md:0075:26", -64, None, lambda t: (10.5, 1.0, 0.5, 0), mac="e8d0fc12ab34"),
            BleSim("name:wh-1000xm5", -61, -61, lambda t: (3.8, 3.7, 1.8, 1), name="WH-1000XM5", start=120,
                   mac="f88a5e3c2b10"),
        ]

        def mac(org: str, tail: str) -> str:
            # A real prefix of that vendor when the OUI list is installed, else a private address.
            p = hub.oui.prefix_for(org) or "02aa00"
            return ":".join(p[i:i + 2] for i in (0, 2, 4)) + ":" + tail

        # (mac, ip, what it announces, DNS queries per minute or a pattern name)
        self.wifi = [
            (mac("Sagemcom", "3e:10:01"), "192.168.1.1",
             [Observation("ssdp", name="Sagemcom", category="router",
                          meta={"server": "Linux/3.4 UPnP/1.0 Sagemcom"}, services=["ssdp"])], 1.0),
            (mac("Google", "8a:22:23"), "192.168.1.23",
             [Observation("mdns", name="Living Room TV", name_key="mdns_fn", model="Chromecast", category="tv",
                          services=["_googlecast"]),
              Observation("ssdp", category="tv", services=["ssdp"], meta={"server": "Linux/4.9 UPnP/1.0 DIAL"})],
             "tv"),
            (mac("Sonos", "51:0c:31"), "192.168.1.31",
             [Observation("mdns", name="Kitchen Sonos", name_key="mdns_fn", category="speaker",
                          services=["_sonos", "_raop"]),
              Observation("ssdp", name="Sonos/80.1 (ZPS27)", category="speaker", services=["ssdp"])], 2.0),
            (mac("HP", "1a:2b:40"), "192.168.1.40",
             [Observation("mdns", name="HP OfficeJet Pro 9010", name_key="mdns_fn", model="HP OfficeJet Pro 9010",
                          category="printer", services=["_ipp", "_printer"])], 0.3),
            (mac("Synology", "9d:00:10"), "192.168.1.10",
             [Observation("mdns", name="DiskStation", name_key="mdns_fn", model="DS920+", category="storage",
                          services=["_smb", "_device-info"])], 3.0),
            (mac("Intel Corporate", "c7:67:52"), "192.168.1.52",
             [Observation("dhcp", name="ROG-G14", category="computer", meta={"vendor_class": "MSFT 5.0"})], 15.0),
            ("da:7e:11:4c:61:02", "192.168.1.61",
             [Observation("dhcp", name="iPhone"),
              Observation("mdns", name="iPhone", name_key="mdns_fn", category="phone", services=["_companion-link"])],
             "phone"),
            (mac("Espressif", "70:aa:70"), "192.168.1.70",
             [Observation("mdns", name="Kitchen Plug", name_key="mdns_fn", category="smart-home", services=["_hap"])],
             0.5),
        ] + [(mac("Espressif", f"e5:{i:02x}:{101 + i:02x}"), ip, [], 0.0) for i, ip in enumerate(NODE_IPS.values())]
        self.guest = ("ae:41:9c:07:77:15", "192.168.1.77",
                      [Observation("dhcp", name="Galaxy-S24", category="phone",
                                   meta={"vendor_class": "android-dhcp-14"}, chatter=3.0)], 8.0)
        self.next_report: dict[tuple[str, str], float] = {}
        self.next_telemetry = 0.0
        self.next_arp = now0 + 20
        self.next_mdns = now0 + 60
        self.guest_joined = False
        self.seeded = hub.db.get_meta("sim_seeded") == "1"
        self.linked = self.seeded
        self.tick = 0

        hub.learning_until = now0 + 15.0  # stay quiet while the house fills in
        # Place the nodes and a few devices the way you would in the viewer (first run only).
        for node_id, (x, y, z, floor, _) in NODES.items():
            node = hub.ensure_node(node_id, now0)
            if not node.placed:
                hub.update_node(node_id, {"position": {"x": x, "y": y, "z": z, "floor": floor}})
        for entry in self.wifi:
            self.present(entry, now0)
        if not self.seeded:
            pins = {"192.168.1.1": (-4.6, 0.4, 1.2, 0), "192.168.1.23": (5.7, 1.1, 0.0, 0),
                    "192.168.1.10": (-0.4, 3.5, -3.6, 1)}
            for dev in list(hub.devices.values()):
                if dev.ip in pins:
                    hub.pin_device(dev.id, *pins[dev.ip])
            hub.db.set_meta("sim_seeded", "1")

    def present(self, entry, t: float) -> None:
        m, ip, obs, _ = entry
        self.hub.wifi_seen(Observation("arp", mac=m, ip=ip, ts=t))
        for o in obs:
            self.hub.wifi_seen(Observation(**{**o.__dict__, "mac": m, "ip": ip, "ts": t}))

    def truth(self, device_id: str, t: float):
        dev = next(b for b in self.ble if "ble:" + b.id == device_id)
        return dev.where(t)

    def step(self, t: float) -> None:
        hub, rng = self.hub, self.rng
        el = t - self.now0
        for dev in self.ble:  # BLE reports, through the real ESPresense parser
            if el < dev.start:
                continue
            pos = dev.where(t)
            if pos is None:
                continue
            for node_id in NODES:
                key = (dev.id, node_id)
                if t < self.next_report.get(key, 0):
                    continue
                self.next_report[key] = t + rng.uniform(0.8, 1.4)
                rssi = _rssi(rng, dev, pos, node_id, self.radio)
                if rssi is None:
                    continue
                payload = {"id": dev.id, "rssi": rssi, "mac": dev.mac, "int": 1000}
                if dev.report1m is not None:
                    payload["rssi@1m"] = dev.report1m
                if dev.name:
                    payload["name"] = dev.name
                msg = parse(f"espresense/devices/{dev.id}/{node_id}", json.dumps(payload).encode())
                if msg:
                    hub.handle_espresense(msg)
        if t >= self.next_telemetry:
            self.next_telemetry = t + 15
            for node_id, ip in NODE_IPS.items():
                msg = parse(f"espresense/rooms/{node_id}/telemetry",
                            json.dumps({"ip": ip, "uptime": int(el) + 3600, "firm": "esp32", "ver": "v4.0.6",
                                        "freeHeap": 81234, "adverts": 400 + self.tick}).encode())
                hub.handle_espresense(msg)
        present = self.wifi + ([self.guest] if self.guest_joined else [])
        if t >= self.next_arp:
            self.next_arp = t + 20
            for entry in present:
                hub.wifi_seen(Observation("arp", mac=entry[0], ip=entry[1], ts=t))
        if t >= self.next_mdns:
            self.next_mdns = t + rng.uniform(60, 120)
            for entry in self.wifi:
                if any(o.source in ("mdns", "ssdp") for o in entry[2]):
                    hub.note_chatter_ip(entry[1], 1.0)
        if not self.guest_joined and el > 50:
            self.guest_joined = True
            self.present(self.guest, t)
        if not self.linked:
            phone_ble = "ble:" + self.ble[0].id
            phone_wifi = next((d for d in hub.devices.values() if d.ip == "192.168.1.61"), None)
            if phone_wifi and phone_ble in hub.devices:
                hub.update_device(phone_wifi.id, {"linkId": phone_ble, "owner": "mine"})
                hub.update_device(phone_ble, {"name": "My iPhone", "owner": "mine"})
                self.linked = True
        for entry in present:  # DNS activity, as Sinkhole would report it
            rate = entry[3]
            if rate == "tv":
                rate = 45.0 if (el % 480) < 180 else 1.5
            elif rate == "phone":
                rate = 30.0 if (el % 90) < 20 else 3.0
            if rate:  # queries per minute, spread over four ticks a second
                hub.note_dns_ip(entry[1], rate / 240 * rng.uniform(0.5, 1.5))
        self.tick += 1


async def run(settings, hub) -> None:
    hub.set_status("sim", "ok", "simulated home: 5 ESPresense nodes, BLE and Wi-Fi devices")
    for s in ("arp", "dhcp", "mdns", "ssdp", "mqtt", "netpulse", "sinkhole"):
        hub.set_status(s, "sim", "simulated")
    sim = Simulation(hub, hub.clock())
    while True:
        sim.step(hub.clock())
        await asyncio.sleep(0.25)
