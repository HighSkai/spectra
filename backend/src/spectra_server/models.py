"""In-memory device and node records. The hub owns them; db.py persists them."""
from __future__ import annotations

from dataclasses import dataclass, field

# Which discovered name wins when you haven't named a device yourself, best first.
NAME_PRIORITY = ("netpulse", "mdns_fn", "sinkhole", "dhcp", "mdns", "espresense", "fingerprint", "ssdp")

CATEGORIES = (
    "router", "phone", "computer", "tablet", "tv", "speaker", "printer", "storage", "smart-home", "camera",
    "wearable", "tracker", "beacon", "node", "console", "iot", "unknown",
)


@dataclass
class Position:
    x: float
    y: float
    z: float
    floor: int | None
    room: str | None
    accuracy: float
    method: str  # trilateration | room | pin | linked | node | hint
    outside: bool = False
    ts: float = 0.0

    def public(self, room_names: dict[str, str]) -> dict:
        return {
            "x": round(self.x, 3), "y": round(self.y, 3), "z": round(self.z, 3), "floor": self.floor,
            "room": self.room, "roomName": room_names.get(self.room or "", None),
            "accuracy": round(self.accuracy, 2), "method": self.method, "outside": self.outside,
        }


@dataclass
class Reading:
    """The latest report for one device from one node."""
    rssi: float
    ts: float
    rssi1m: float | None = None
    distance: float | None = None


@dataclass
class Device:
    id: str
    kind: str  # wifi | ble
    first_seen: float
    last_seen: float
    mac: str | None = None
    ip: str | None = None
    name: str | None = None  # set by you; overrides every discovered name
    vendor: str | None = None
    model: str | None = None
    category: str | None = None
    identity: str = "identified"  # identified | fingerprint | private
    owner: str = "unknown"  # mine | guest | unknown
    hidden: bool = False
    blocked: bool = False
    link_id: str | None = None
    pin: tuple[float, float, float, int | None] | None = None
    room_hint: str | None = None
    notes: str = ""
    meta: dict = field(default_factory=dict)

    # live state, rebuilt after a restart
    online: bool = False
    position: Position | None = None
    readings: dict[str, Reading] = field(default_factory=dict)
    activity: float = 0.0

    @property
    def names(self) -> dict[str, str]:
        return self.meta.setdefault("names", {})

    @property
    def sources(self) -> dict[str, float]:
        return self.meta.setdefault("sources", {})

    def display_name(self) -> str:
        if self.name:
            return self.name
        names = self.names
        for source in NAME_PRIORITY:
            if names.get(source):
                return names[source]
        if self.vendor:
            return f"{self.vendor} device"
        if self.kind == "wifi" and self.identity == "private":
            return "Device with a private address"
        return self.mac or self.id

    def best_rssi(self, now: float, max_age: float = 15.0) -> float | None:
        fresh = [r.rssi for r in self.readings.values() if now - r.ts <= max_age]
        return max(fresh) if fresh else None

    def to_row(self) -> dict:
        pin = self.pin or (None, None, None, None)
        return {
            "id": self.id, "kind": self.kind, "mac": self.mac, "ip": self.ip, "name": self.name,
            "vendor": self.vendor, "model": self.model, "category": self.category, "identity": self.identity,
            "owner": self.owner, "hidden": self.hidden, "blocked": self.blocked, "link_id": self.link_id,
            "pin_x": pin[0], "pin_y": pin[1], "pin_z": pin[2], "pin_floor": pin[3], "room_hint": self.room_hint,
            "notes": self.notes, "meta": self.meta, "first_seen": self.first_seen, "last_seen": self.last_seen,
        }

    @classmethod
    def from_row(cls, r: dict) -> Device:
        pin = None
        if r.get("pin_x") is not None:
            pin = (r["pin_x"], r["pin_y"], r["pin_z"], r["pin_floor"])
        return cls(
            id=r["id"], kind=r["kind"], first_seen=r["first_seen"], last_seen=r["last_seen"], mac=r["mac"],
            ip=r["ip"], name=r["name"], vendor=r["vendor"], model=r["model"], category=r["category"],
            identity=r["identity"], owner=r["owner"], hidden=bool(r["hidden"]), blocked=bool(r["blocked"]),
            link_id=r["link_id"], pin=pin, room_hint=r["room_hint"], notes=r["notes"] or "", meta=r["meta"] or {},
        )

    def public(self, now: float, room_names: dict[str, str]) -> dict:
        m = self.meta
        fresh = {node: round(r.rssi, 1) for node, r in self.readings.items() if now - r.ts <= 15}
        return {
            "id": self.id,
            "kind": self.kind,
            "name": self.display_name(),
            "customName": self.name,
            "names": dict(self.names),
            "mac": self.mac,
            "ip": self.ip,
            "vendor": self.vendor,
            "model": self.model,
            "category": self.category or "unknown",
            "identity": self.identity,
            "owner": self.owner,
            "hidden": self.hidden,
            "blocked": self.blocked,
            "linkId": self.link_id,
            "pin": None if not self.pin else {"x": self.pin[0], "y": self.pin[1], "z": self.pin[2],
                                              "floor": self.pin[3]},
            "roomHint": self.room_hint,
            "notes": self.notes,
            "firstSeen": self.first_seen,
            "lastSeen": self.last_seen,
            "online": self.online,
            "sources": sorted(self.sources),
            "services": m.get("services", [])[:24],
            "fingerprint": m.get("fingerprint"),
            "macs": m.get("macs", [])[-8:],
            "netpulse": m.get("netpulse"),
            "position": self.position.public(room_names) if self.position else None,
            "rssi": max(fresh.values()) if fresh else None,
            "nodes": fresh,
            "activity": round(self.activity, 3),
        }


@dataclass
class Node:
    """An ESPresense node, named by its room id in the MQTT topics."""
    id: str
    first_seen: float
    last_seen: float
    name: str | None = None
    x: float | None = None
    y: float | None = None
    z: float | None = None
    floor: int | None = None
    rssi_offset: float = 0.0
    exponent: float | None = None
    meta: dict = field(default_factory=dict)
    online: bool = False

    @property
    def placed(self) -> bool:
        return self.x is not None and self.z is not None

    @property
    def pos(self) -> tuple[float, float, float]:
        return (self.x or 0.0, self.y or 0.0, self.z or 0.0)

    def to_row(self) -> dict:
        return {"id": self.id, "name": self.name, "x": self.x, "y": self.y, "z": self.z, "floor": self.floor,
                "rssi_offset": self.rssi_offset, "exponent": self.exponent, "meta": self.meta,
                "first_seen": self.first_seen, "last_seen": self.last_seen}

    @classmethod
    def from_row(cls, r: dict) -> Node:
        return cls(id=r["id"], name=r["name"], x=r["x"], y=r["y"], z=r["z"], floor=r["floor"],
                   rssi_offset=r["rssi_offset"] or 0.0, exponent=r["exponent"], meta=r["meta"] or {},
                   first_seen=r["first_seen"], last_seen=r["last_seen"])

    def public(self, now: float) -> dict:
        t = self.meta.get("telemetry", {})
        return {
            "id": self.id, "name": self.name or self.id.replace("_", " ").replace("-", " ").title(),
            "position": None if not self.placed else {"x": self.x, "y": self.y, "z": self.z, "floor": self.floor},
            "online": self.online, "lastSeen": self.last_seen, "rssiOffset": round(self.rssi_offset, 2),
            "exponent": None if self.exponent is None else round(self.exponent, 2),
            "calibration": self.meta.get("calibration"),
            "ip": t.get("ip"), "firmware": t.get("ver") or t.get("firm"), "uptime": t.get("uptime"),
            "telemetry": {k: v for k, v in t.items() if isinstance(v, (int, float, str)) and len(str(v)) < 64},
        }
