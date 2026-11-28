"""The hub: every device and node, merged from all sources, located, stored and streamed live.

Everything runs on the event loop thread. Sources call wifi_seen() / handle_espresense(); the app's
background loops call tick_locate(), tick_presence(), flush(), flush_live(), calibrate() and prune().
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from dataclasses import dataclass, replace

from . import categories
from .ble.espresense import DeviceReport, Status, Telemetry
from .ble.fingerprint import classify
from .ble.locate import DEFAULT_RSSI1M, Locator, fit_node
from .models import Device, Node, Position, Reading
from .netutil import in_subnet
from .oui import OuiTable, is_private, is_unicast, normalize_mac
from .scene import House, room_radius
from .wifi import Observation

log = logging.getLogger("spectra.hub")

SIGNAL_BUCKET = 10
RATE_TAU = 60.0
NODE_OFFLINE_S = 300.0
NEW_GRACE_S = 3.0
CALIBRATION_EVERY_S = 15.0


class NotFound(LookupError):
    pass


class Invalid(ValueError):
    pass


@dataclass
class _Rates:
    dns: float = 0.0
    chatter: float = 0.0
    t: float = 0.0

    def decay(self, now: float) -> None:
        if now > self.t:
            f = math.exp(-(now - self.t) / RATE_TAU)
            self.dns *= f
            self.chatter *= f
        self.t = max(self.t, now)


class _Subscriber:
    def __init__(self, hub: Hub):
        self.hub = hub
        self.queue: asyncio.Queue[str] = asyncio.Queue(maxsize=200)

    def put(self, data: str) -> None:
        try:
            self.queue.put_nowait(data)
        except asyncio.QueueFull:
            # A slow client: drop what it hasn't read and give it a fresh snapshot instead.
            while not self.queue.empty():
                self.queue.get_nowait()
            self.queue.put_nowait(json.dumps(self.hub.snapshot(), separators=(",", ":")))


class Hub:
    def __init__(self, settings, db, house: House, oui: OuiTable, clock=time.time):
        self.settings = settings
        self.db = db
        self.oui = oui
        self.clock = clock
        self.devices: dict[str, Device] = {}
        self.nodes: dict[str, Node] = {}
        self.ip_to_mac: dict[str, str] = {}
        self.node_ips: dict[str, str] = {}
        self.pending_ip: dict[str, list[tuple[float, Observation]]] = {}
        self.status: dict[str, dict] = {}
        self.subscribers: set[_Subscriber] = set()
        self.dirty_db: set[str] = set()
        self.dirty_nodes: set[str] = set()
        self.dirty_live: set[str] = set()
        self.nodes_changed = False
        self.rates: dict[str, _Rates] = {}
        self.signal_acc: dict[tuple[str, str, int], list[float]] = {}
        self.pending_positions: list[tuple] = []
        self.pending_calibration: list[tuple] = []
        self.last_stored: dict[str, tuple] = {}
        self.calib_last: dict[str, float] = {}
        self.activity_minute = 0
        self.pending_new: list[tuple[float, str, bool]] = []
        self.home_ok = True
        self.sinkhole = None
        self.netpulse = None
        self.house = house
        self.locator = Locator(house)
        self.room_names = {r.id: r.name for r in house.rooms}

        now = clock()
        created = db.get_meta("created_at")
        if created is None:
            created = str(now)
            db.set_meta("created_at", created)
        self.learning_until = float(created) + settings.learning_s
        for row in db.load_devices():
            d = Device.from_row(row)
            self.devices[d.id] = d
            if d.kind == "wifi" and d.ip and d.mac:
                self.ip_to_mac[d.ip] = d.mac
        for row in db.load_nodes():
            n = Node.from_row(row)
            self.nodes[n.id] = n
            ip = n.meta.get("telemetry", {}).get("ip")
            if isinstance(ip, str):
                self.node_ips[ip] = n.id

    # helpers ------------------------------------------------------------------------------

    def set_house(self, house: House) -> None:
        self.house = house
        self.locator.house = house
        self.room_names = {r.id: r.name for r in house.rooms}
        self.dirty_live.update(d.id for d in self.devices.values() if d.position)

    def set_status(self, source: str, state: str, detail: str) -> None:
        prev = self.status.get(source)
        if prev and prev["state"] == state and prev["detail"] == detail:
            return
        self.status[source] = {"state": state, "detail": detail, "at": self.clock()}
        if not prev or prev["state"] != state:
            log.info("%s: %s - %s", source, state, detail)
        self.publish({"t": "status", "status": self.status})

    def event(self, type_: str, dev: Device | None, detail: dict | None = None, ts: float | None = None) -> dict:
        ts = ts or self.clock()
        detail = dict(detail or {})
        if dev is not None:
            detail.setdefault("name", dev.display_name())
            detail.setdefault("kind", dev.kind)
        eid = self.db.add_event(ts, dev.id if dev else None, type_, detail)
        ev = {"id": eid, "ts": ts, "device": dev.id if dev else None, "type": type_, "detail": detail}
        self.publish({"t": "event", "event": ev})
        return ev

    def _rate(self, device_id: str, now: float) -> _Rates:
        r = self.rates.get(device_id)
        if r is None:
            r = self.rates[device_id] = _Rates(t=now)
        r.decay(now)
        return r

    def device(self, device_id: str) -> Device:
        d = self.devices.get(device_id)
        if d is None:
            raise NotFound(device_id)
        return d

    def _touch(self, dev: Device, live: bool = True) -> None:
        self.dirty_db.add(dev.id)
        if live:
            self.dirty_live.add(dev.id)

    # Wi-Fi --------------------------------------------------------------------------------

    def wifi_seen(self, obs: Observation) -> Device | None:
        now = obs.ts or self.clock()
        mac = normalize_mac(obs.mac)
        ip = obs.ip if obs.ip and in_subnet(obs.ip, self.settings.subnet) else None
        if mac is None and ip:
            mac = self.ip_to_mac.get(ip)
        if mac is None:
            if ip:
                waiting = self.pending_ip.setdefault(ip, [])
                waiting.append((now, obs))
                del waiting[:-8]
            return None
        if not is_unicast(mac):
            return None

        dev_id = f"wifi:{mac}"
        dev = self.devices.get(dev_id)
        created = dev is None
        if dev is None:
            dev = Device(id=dev_id, kind="wifi", first_seen=now, last_seen=now if obs.presence else 0.0, mac=mac)
            dev.identity = "private" if is_private(mac) else "identified"
            dev.vendor = self.oui.lookup(mac)
            guess = categories.from_vendor(dev.vendor)
            if guess:
                dev.category = guess
                dev.meta["category_conf"] = categories.CONFIDENCE["vendor"]
            self.devices[dev_id] = dev
        changed = created

        if ip and dev.ip != ip:
            other_mac = self.ip_to_mac.get(ip)
            if other_mac and other_mac != mac:
                other = self.devices.get(f"wifi:{other_mac}")
                if other and other.ip == ip:
                    other.ip = None
                    self._touch(other)
            if dev.ip and self.ip_to_mac.get(dev.ip) == mac:
                del self.ip_to_mac[dev.ip]
            old, dev.ip = dev.ip, ip
            self.ip_to_mac[ip] = mac
            if old and not created:
                self.event("ip-changed", dev, {"from": old, "to": ip}, ts=now)
            changed = True
        elif ip:
            self.ip_to_mac[ip] = mac

        if obs.name:
            key = obs.name_key or obs.source
            name = obs.name.strip()[:64]
            if name and dev.names.get(key) != name:
                dev.names[key] = name
                changed = True
        if obs.vendor and dev.vendor != obs.vendor and (obs.source == "netpulse" or not dev.vendor):
            dev.vendor = obs.vendor[:64]
            changed = True
        if obs.model and dev.model != obs.model and (obs.source == "netpulse" or not dev.model):
            dev.model = obs.model[:64]
            changed = True
        category, conf = obs.category, categories.CONFIDENCE.get(obs.source, 30)
        if not category and obs.name:
            category, conf = categories.from_name(obs.name), categories.CONFIDENCE["name"]
        if category and dev.category != category and conf >= dev.meta.get("category_conf", 0):
            dev.category = category
            dev.meta["category_conf"] = conf
            changed = True
        if obs.room_hint is not None and obs.room_hint != dev.room_hint:
            dev.room_hint = obs.room_hint[:64] or None
            changed = True
        if obs.services:
            have = set(dev.meta.get("services", []))
            merged = have | set(obs.services)
            if merged != have:
                dev.meta["services"] = sorted(merged)
                changed = True
        if obs.meta:
            bucket = dev.meta.setdefault(obs.source, {})
            for k, v in obs.meta.items():
                if bucket.get(k) != v:
                    bucket[k] = v

        dev.sources[obs.source] = now
        if obs.presence:
            dev.last_seen = max(dev.last_seen, now)
            if not dev.online:
                dev.online = True
                changed = True
                if not created:
                    self.event("online", dev, ts=now)
        if obs.chatter:
            self._rate(dev.id, now).chatter += obs.chatter
        self._touch(dev, live=changed or obs.presence)
        if created:
            self._announce_new(dev, now)

        if ip and ip in self.pending_ip:
            for t, waiting in self.pending_ip.pop(ip):
                if now - t < 600:
                    waiting.mac = mac
                    self.wifi_seen(waiting)
        return dev

    def note_chatter_ip(self, ip: str | None, weight: float, dns: bool = False) -> None:
        if not ip:
            return
        mac = self.ip_to_mac.get(ip)
        dev = self.devices.get(f"wifi:{mac}") if mac else None
        if dev is None:
            return
        now = self.clock()
        r = self._rate(dev.id, now)
        if dns:
            r.dns += weight
        else:
            r.chatter += weight
            dev.last_seen = now
            if not dev.online:
                dev.online = True
                self.event("online", dev, ts=now)
                self._touch(dev)

    def note_dns_ip(self, ip: str, count: float = 1.0) -> None:
        self.note_chatter_ip(ip, count, dns=True)

    def sinkhole_client(self, ip: str, name: str | None, category: str | None, sid: str) -> None:
        self.wifi_seen(Observation("sinkhole", ip=ip, name=name, category=category, meta={"id": sid},
                                   presence=False))

    def sinkhole_blocked(self, ips: set[str]) -> None:
        for dev in self.devices.values():
            if dev.kind != "wifi":
                continue
            blocked = bool(dev.ip and dev.ip in ips)
            if blocked != dev.blocked:
                dev.blocked = blocked
                self._touch(dev)

    def netpulse_alert(self, alert: dict) -> bool:
        now = self.clock()
        dev = None
        host = alert.get("host")
        if host and host in self.ip_to_mac:
            dev = self.devices.get(f"wifi:{self.ip_to_mac[host]}")
        if dev is None and alert.get("name"):
            want = alert["name"].strip().lower()
            dev = next((d for d in self.devices.values() if (d.names.get("netpulse") or "").lower() == want), None)
        detail = {"status": alert["status"], "title": alert.get("title", "")[:200]}
        if dev is not None:
            dev.meta["netpulse"] = {"status": alert["status"], "at": now, "title": detail["title"]}
            self._touch(dev)
        self.event("netpulse", dev, detail, ts=now)
        return dev is not None

    def check_gateway(self, ip: str | None, mac: str | None) -> None:
        mac = normalize_mac(mac)
        if not mac:
            return
        expected = normalize_mac(self.settings.gateway_mac) or self.db.get_meta("gateway_mac")
        if expected is None:
            self.db.set_meta("gateway_mac", mac)
            log.info("home gateway %s is %s (remembered)", ip, mac)
            expected = mac
        ok = mac == expected
        if ok != self.home_ok:
            self.home_ok = ok
            if ok:
                self.set_status("network", "ok", f"gateway {ip} is your home gateway")
            else:
                self.set_status("network", "paused",
                                f"gateway {ip} is {mac}, not your home gateway {expected}: active discovery paused")
        elif ok and "network" not in self.status:
            self.set_status("network", "ok", f"gateway {ip} is your home gateway")

    # Bluetooth ----------------------------------------------------------------------------

    def handle_espresense(self, msg) -> None:
        if isinstance(msg, DeviceReport):
            self.ble_report(msg)
        elif isinstance(msg, Telemetry):
            self.node_telemetry(msg)
        elif isinstance(msg, Status):
            node = self.ensure_node(msg.node, self.clock())
            if node.online != msg.online:
                node.online = msg.online
                self.nodes_changed = True
                self.event("node-online" if msg.online else "node-offline", None, {"node": node.id})

    def ensure_node(self, node_id: str, now: float) -> Node:
        node = self.nodes.get(node_id)
        if node is None:
            node = Node(id=node_id, first_seen=now, last_seen=now)
            self.nodes[node_id] = node
            self.dirty_nodes.add(node_id)
            self.nodes_changed = True
        return node

    def _seen_node(self, node: Node, now: float) -> None:
        node.last_seen = now
        if not node.online:
            node.online = True
            self.nodes_changed = True
            self.dirty_nodes.add(node.id)

    def node_telemetry(self, t: Telemetry) -> None:
        now = self.clock()
        node = self.ensure_node(t.node, now)
        self._seen_node(node, now)
        node.meta["telemetry"] = {k: v for k, v in t.data.items()
                                  if isinstance(v, (int, float, str, bool)) and len(str(v)) <= 64}
        ip = t.data.get("ip")
        if isinstance(ip, str) and in_subnet(ip, self.settings.subnet):
            self.node_ips[ip] = node.id
            mac = self.ip_to_mac.get(ip)
            dev = self.devices.get(f"wifi:{mac}") if mac else None
            if dev is not None and dev.names.get("espresense") != f"ESPresense {node.id}":
                dev.names["espresense"] = f"ESPresense {node.id}"
                dev.category, dev.meta["category_conf"] = "node", categories.CONFIDENCE["node"]
                self._touch(dev)
        self.dirty_nodes.add(node.id)
        self.nodes_changed = True

    def ble_report(self, rep: DeviceReport) -> Device | None:
        fp = classify(rep.id, rep.name)
        if fp is None:
            return None
        now = self.clock()
        node = self.ensure_node(rep.node, now)
        self._seen_node(node, now)
        dev_id = f"ble:{rep.id}"
        dev = self.devices.get(dev_id)
        created = dev is None
        if dev is None:
            dev = Device(id=dev_id, kind="ble", first_seen=now, last_seen=now, identity=fp.identity,
                         vendor=fp.vendor, category=fp.category)
            dev.meta["fingerprint"] = fp.public()
            dev.names["fingerprint"] = fp.label
            self.devices[dev_id] = dev
        if rep.name and dev.names.get("espresense") != rep.name:
            dev.names["espresense"] = rep.name
        if rep.mac:
            mac = normalize_mac(rep.mac)
            macs = dev.meta.setdefault("macs", [])
            if mac and mac not in macs:
                macs.append(mac)
                del macs[:-16]
            dev.mac = mac
        dev.readings[node.id] = Reading(rep.rssi, now, rep.rssi1m, rep.distance)
        dev.last_seen = now
        dev.sources["espresense"] = now
        if not dev.online:
            dev.online = True
            if not created and dev.identity == "identified":
                self.event("online", dev, ts=now)
        key = (dev_id, node.id, int(now // SIGNAL_BUCKET * SIGNAL_BUCKET))
        acc = self.signal_acc.get(key)
        if acc is None:
            self.signal_acc[key] = [rep.rssi, rep.rssi, rep.rssi, 1]
        else:
            acc[0] += rep.rssi
            acc[1] = min(acc[1], rep.rssi)
            acc[2] = max(acc[2], rep.rssi)
            acc[3] += 1
        self._touch(dev)
        if created:
            self._announce_new(dev, now)
        return dev

    # new devices ----------------------------------------------------------------------------

    def _announce_new(self, dev: Device, now: float) -> None:
        """Queue the new-device event. It goes out a few seconds later, so the names a device sends
        right after joining (its DHCP hostname, mDNS name) are in the alert."""
        if dev.kind == "wifi" and dev.last_seen == 0.0:
            return  # only known from an inventory: not "new on the network"
        self.pending_new.append((now + NEW_GRACE_S, dev.id, now < self.learning_until))

    def _publish_new(self, now: float) -> None:
        due = [p for p in self.pending_new if p[0] <= now]
        if not due:
            return
        self.pending_new = [p for p in self.pending_new if p[0] > now]
        for _, device_id, learning in due:
            dev = self.devices.get(device_id)
            if dev is None:
                continue
            if dev.kind == "ble":
                rssi = dev.best_rssi(now)
                alert = dev.identity == "identified" and rssi is not None and rssi >= -80
            else:
                alert = True
            if dev.identity == "fingerprint" and not alert:
                continue
            self.event("new", dev, {"learning": learning, "alert": alert and not learning}, ts=dev.first_seen)
            if alert and not learning:
                self.publish({"t": "device-new", "device": dev.public(now, self.room_names)})

    # positions --------------------------------------------------------------------------------

    def _position_for(self, dev: Device, now: float) -> Position | None:
        h = self.house
        if dev.pin:
            x, y, z, floor = dev.pin
            room = h.room_at(x, z, floor)
            if dev.kind == "ble":
                self._calibration_sample(dev, now)
            return Position(x, y, z, floor, room.id if room else None, 0.1, "pin", ts=now)
        if dev.kind == "ble":
            est = self.locator.estimate(dev, self.nodes, now)
            if est is not None:
                return est
            return dev.position
        if dev.link_id:
            other = self.devices.get(dev.link_id)
            if other and other.position:
                return replace(other.position, method="linked", ts=now)
        if dev.ip and dev.ip in self.node_ips:
            node = self.nodes.get(self.node_ips[dev.ip])
            if node and node.placed:
                room = h.room_at(node.x, node.z, node.floor)
                return Position(node.x, node.y or h.device_height(node.floor), node.z, node.floor,
                                room.id if room else None, 0.2, "node", ts=now)
        room = h.room_named(dev.room_hint) if dev.room_hint else None
        if room is None and (dev.name or dev.names.get("netpulse") or dev.names.get("mdns_fn")):
            room = h.room_named(dev.name or dev.names.get("netpulse") or dev.names.get("mdns_fn"))
        if room:
            cx, cz = room.centroid
            return Position(cx, h.device_height(room.floor), cz, room.floor, room.id, room_radius(room), "hint", ts=now)
        return None

    def _set_position(self, dev: Device, pos: Position | None, now: float) -> None:
        old = dev.position
        if pos is None:
            if old is not None:
                dev.position = None
                self.dirty_live.add(dev.id)
            return
        if (old is None or old.method != pos.method or old.room != pos.room or old.outside != pos.outside
                or math.dist((old.x, old.y, old.z), (pos.x, pos.y, pos.z)) > 0.03
                or abs(old.accuracy - pos.accuracy) > 0.1):
            dev.position = pos
            self.dirty_live.add(dev.id)
        if dev.online:
            last = self.last_stored.get(dev.id)
            if (last is None or last[4] != pos.method or now - last[0] >= 60
                    or math.dist(last[1:4], (pos.x, pos.y, pos.z)) > 0.25):
                self.pending_positions.append((dev.id, round(now, 2), round(pos.x, 3), round(pos.y, 3),
                                               round(pos.z, 3), pos.floor, pos.room, round(pos.accuracy, 2),
                                               pos.method))
                self.last_stored[dev.id] = (now, pos.x, pos.y, pos.z, pos.method)

    def _calibration_sample(self, dev: Device, now: float) -> None:
        if now - self.calib_last.get(dev.id, 0.0) < CALIBRATION_EVERY_S:
            return
        self.calib_last[dev.id] = now
        px, py, pz, _ = dev.pin
        for node_id, r in dev.readings.items():
            node = self.nodes.get(node_id)
            if node is None or not node.placed or now - r.ts > 5:
                continue
            d = math.dist((px, py, pz), node.pos)
            y = r.rssi - (r.rssi1m if r.rssi1m is not None else DEFAULT_RSSI1M)
            self.pending_calibration.append((node_id, dev.id, int(now), round(d, 3), round(y, 2)))

    def _activity(self, dev: Device, now: float) -> float:
        if not dev.online:
            return 0.0
        if dev.kind == "ble":
            return min(1.0, 0.15 + 0.85 * min(self.locator.speed(dev.id) / 1.2, 1.0))
        r = self.rates.get(dev.id)
        if r is None:
            return 0.0
        r.decay(now)
        return max(1 - math.exp(-r.dns / 30.0), 1 - math.exp(-r.chatter / 4.0))

    def tick_locate(self, now: float | None = None) -> None:
        now = now or self.clock()
        for dev in list(self.devices.values()):
            if dev.kind == "wifi" and dev.link_id:
                continue
            self._set_position(dev, self._position_for(dev, now), now)
        for dev in self.devices.values():  # linked devices follow after their targets moved
            if dev.kind == "wifi" and dev.link_id:
                self._set_position(dev, self._position_for(dev, now), now)
        for dev in self.devices.values():
            act = self._activity(dev, now)
            if abs(act - dev.activity) > 0.02 or (act == 0 and dev.activity != 0):
                dev.activity = act
                self.dirty_live.add(dev.id)

    def tick_presence(self, now: float | None = None) -> None:
        now = now or self.clock()
        for dev in self.devices.values():
            if dev.kind == "ble":
                for node_id in [k for k, r in dev.readings.items() if now - r.ts > 60]:
                    del dev.readings[node_id]
            if not dev.online:
                continue
            limit = self.settings.ble_offline_s if dev.kind == "ble" else self.settings.wifi_offline_s
            if now - dev.last_seen > limit:
                dev.online = False
                self._touch(dev)
                if dev.identity != "fingerprint":
                    self.event("offline", dev, ts=now)
        for node in self.nodes.values():
            if node.online and now - node.last_seen > NODE_OFFLINE_S:
                node.online = False
                self.nodes_changed = True
        for ip in [ip for ip, items in self.pending_ip.items() if all(now - t > 600 for t, _ in items)]:
            del self.pending_ip[ip]

    # storage ----------------------------------------------------------------------------------

    def flush(self, now: float | None = None) -> None:
        now = now or self.clock()
        if self.dirty_db:
            self.db.save_devices([self.devices[i].to_row() for i in self.dirty_db if i in self.devices])
            self.dirty_db.clear()
        if self.dirty_nodes:
            self.db.save_nodes([self.nodes[i].to_row() for i in self.dirty_nodes if i in self.nodes])
            self.dirty_nodes.clear()
        current = int(now // SIGNAL_BUCKET * SIGNAL_BUCKET)
        done = [k for k in self.signal_acc if k[2] < current]
        if done:
            rows = []
            for k in done:
                s, lo, hi, n = self.signal_acc.pop(k)
                rows.append((k[0], k[1], k[2], round(s / n, 1), lo, hi, int(n)))
            self.db.add_signal(rows)
        if self.pending_positions:
            self.db.add_positions(self.pending_positions)
            self.pending_positions = []
        if self.pending_calibration:
            self.db.add_calibration(self.pending_calibration)
            self.pending_calibration = []
        minute = int(now // 60 * 60)
        if minute != self.activity_minute:
            self.activity_minute = minute
            rows = []
            for dev in self.devices.values():
                if dev.online:
                    r = self.rates.get(dev.id)
                    count = round(r.dns + r.chatter, 2) if r else 0
                    rows.append((dev.id, minute, round(dev.activity, 3), count))
            self.db.add_activity(rows)

    def calibrate(self, now: float | None = None) -> None:
        now = now or self.clock()
        for node in self.nodes.values():
            rows = self.db.calibration(node.id, now - 7 * 86400)
            fit = fit_node([(d, y) for _, d, y in rows])
            if fit is None:
                continue
            node.rssi_offset = fit["offset"]
            node.exponent = fit["exponent"]
            node.meta["calibration"] = {**{k: round(v, 3) if isinstance(v, float) else v for k, v in fit.items()},
                                        "devices": len({r[0] for r in rows}), "at": now}
            self.dirty_nodes.add(node.id)
            self.nodes_changed = True

    def prune(self, now: float | None = None) -> None:
        now = now or self.clock()
        keep = self.settings.keep_unclaimed_h * 3600
        unclaimed = [d.id for d in self.devices.values() if d.owner != "mine"]
        self.db.prune(now - keep, now - self.settings.keep_mine_days * 86400, unclaimed)
        for dev in list(self.devices.values()):
            if (dev.kind == "ble" and dev.owner == "unknown" and not dev.pin and not dev.name
                    and now - dev.last_seen > keep):
                self._forget(dev.id)

    # live stream ------------------------------------------------------------------------------

    def subscribe(self) -> _Subscriber:
        sub = _Subscriber(self)
        self.subscribers.add(sub)
        return sub

    def unsubscribe(self, sub: _Subscriber) -> None:
        self.subscribers.discard(sub)

    def publish(self, msg: dict) -> None:
        if not self.subscribers:
            return
        data = json.dumps(msg, separators=(",", ":"))
        for sub in list(self.subscribers):
            sub.put(data)

    def flush_live(self, now: float | None = None) -> None:
        now = now or self.clock()
        self._publish_new(now)
        if self.dirty_live:
            devices = [self.devices[i].public(now, self.room_names) for i in self.dirty_live if i in self.devices]
            self.dirty_live.clear()
            if devices:
                self.publish({"t": "devices", "devices": devices})
        if self.nodes_changed:
            self.nodes_changed = False
            self.publish({"t": "nodes", "nodes": [n.public(now) for n in self.nodes.values()]})

    def snapshot(self) -> dict:
        now = self.clock()
        return {
            "t": "hello", "now": now, "scene": self.house.name,
            "devices": [d.public(now, self.room_names) for d in self.devices.values()],
            "nodes": [n.public(now) for n in self.nodes.values()],
            "status": self.status, "learning": now < self.learning_until,
            "features": {"sinkhole": bool(self.sinkhole and self.sinkhole.connected),
                         "sinkholeConfigured": self.sinkhole is not None,
                         "netpulse": self.netpulse is not None, "sim": self.settings.sim},
        }

    # actions from the viewer --------------------------------------------------------------------

    def update_device(self, device_id: str, patch: dict) -> Device:
        dev = self.device(device_id)
        if "name" in patch:
            name = patch["name"]
            if name is not None and not isinstance(name, str):
                raise Invalid("name must be text")
            dev.name = (name or "").strip()[:64] or None
        if "owner" in patch:
            if patch["owner"] not in ("mine", "guest", "unknown"):
                raise Invalid("owner must be mine, guest or unknown")
            dev.owner = patch["owner"]
        if "hidden" in patch:
            dev.hidden = bool(patch["hidden"])
        if "notes" in patch:
            dev.notes = str(patch["notes"] or "")[:500]
        if "category" in patch:
            if patch["category"] not in categories_all():
                raise Invalid("unknown category")
            dev.category = patch["category"]
            dev.meta["category_conf"] = categories.CONFIDENCE["user"]
        if "linkId" in patch:
            link = patch["linkId"]
            if link is not None and (link == dev.id or link not in self.devices):
                raise Invalid("link must name another device")
            dev.link_id = link
        self._touch(dev)
        self.tick_locate()
        return dev

    def pin_device(self, device_id: str, x: float, y: float | None, z: float, floor: int | None) -> Device:
        dev = self.device(device_id)
        for v in (x, z) + ((y,) if y is not None else ()):
            if not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v) > 1000:
                raise Invalid("pin coordinates must be finite metres")
        if floor is not None and self.house.floors and self.house.floor(floor) is None:
            raise Invalid(f"no floor {floor}")
        if y is None:
            y = self.house.device_height(floor)
        dev.pin = (float(x), float(y), float(z), floor)
        self.locator.forget(dev.id)
        self._touch(dev)
        self.event("pinned", dev, {"x": round(x, 2), "z": round(z, 2), "floor": floor})
        self.tick_locate()
        return dev

    def unpin_device(self, device_id: str) -> Device:
        dev = self.device(device_id)
        if dev.pin:
            dev.pin = None
            if dev.kind == "wifi":
                dev.position = None
            self._touch(dev)
            self.event("unpinned", dev)
            self.tick_locate()
        return dev

    def _forget(self, device_id: str) -> None:
        dev = self.devices.pop(device_id, None)
        if dev is None:
            return
        if dev.ip and self.ip_to_mac.get(dev.ip) == dev.mac:
            del self.ip_to_mac[dev.ip]
        for other in self.devices.values():
            if other.link_id == device_id:
                other.link_id = None
                self._touch(other)
        self.locator.forget(device_id)
        self.rates.pop(device_id, None)
        self.last_stored.pop(device_id, None)
        self.dirty_db.discard(device_id)
        self.dirty_live.discard(device_id)
        self.db.delete_device(device_id)
        self.publish({"t": "device-removed", "id": device_id})

    def forget_device(self, device_id: str) -> None:
        self.device(device_id)
        self._forget(device_id)

    async def set_blocked(self, device_id: str, blocked: bool) -> Device:
        dev = self.device(device_id)
        if dev.kind != "wifi" or not dev.ip:
            raise Invalid("only Wi-Fi devices with an IP address can be blocked in Sinkhole")
        if self.sinkhole is None:
            raise Invalid("Sinkhole isn't set up: set SPECTRA_SINKHOLE_URL")
        if blocked:
            await self.sinkhole.block(dev)
        else:
            await self.sinkhole.unblock(dev)
        dev.blocked = blocked
        self._touch(dev)
        self.event("blocked" if blocked else "unblocked", dev, {"ip": dev.ip})
        return dev

    def node(self, node_id: str) -> Node:
        n = self.nodes.get(node_id)
        if n is None:
            raise NotFound(node_id)
        return n

    def update_node(self, node_id: str, patch: dict) -> Node:
        node = self.node(node_id)
        if "name" in patch:
            node.name = (str(patch["name"] or "")).strip()[:48] or None
        if "position" in patch:
            p = patch["position"]
            if p is None:
                node.x = node.y = node.z = node.floor = None
            else:
                try:
                    x, z = float(p["x"]), float(p["z"])
                    floor = p.get("floor")
                    floor = None if floor is None else int(floor)
                    y = float(p["y"]) if p.get("y") is not None else self.house.device_height(floor) + 0.2
                except (KeyError, TypeError, ValueError) as exc:
                    raise Invalid("position needs x, z and optionally y and floor") from exc
                if not all(math.isfinite(v) and abs(v) < 1000 for v in (x, y, z)):
                    raise Invalid("position must be finite metres")
                node.x, node.y, node.z, node.floor = x, y, z, floor
            # A moved node invalidates what was learned about it.
            node.rssi_offset, node.exponent = 0.0, None
            node.meta.pop("calibration", None)
            self.db.conn.execute("DELETE FROM calibration WHERE node=?", (node.id,))
        self.dirty_nodes.add(node.id)
        self.nodes_changed = True
        return node

    def forget_node(self, node_id: str) -> None:
        self.node(node_id)
        del self.nodes[node_id]
        for ip in [ip for ip, n in self.node_ips.items() if n == node_id]:
            del self.node_ips[ip]
        for dev in self.devices.values():
            dev.readings.pop(node_id, None)
        self.db.delete_node(node_id)
        self.nodes_changed = True

    # history --------------------------------------------------------------------------------

    def history(self, device_id: str, hours: float) -> dict:
        dev = self.device(device_id)
        now = self.clock()
        since = now - hours * 3600
        signal: dict[str, list] = {}
        for node, ts, rssi, lo, hi in self.db.signal(device_id, since):
            signal.setdefault(node, []).append([ts, rssi, lo, hi])
        return {
            "id": dev.id, "since": since, "now": now,
            "signal": signal,
            "activity": [[ts, score, count] for ts, score, count in self.db.activity(device_id, since)],
            "positions": [list(p[1:]) for p in self.db.positions(since, now, device_id)],
            "events": self.db.events(since, now, device_id, limit=300),
        }

    def timeline(self, hours: float) -> dict:
        now = self.clock()
        since = now - hours * 3600
        tracks: dict[str, list] = {}
        for dev_id, ts, x, y, z, floor, room, acc, method in self.db.positions(since, now):
            tracks.setdefault(dev_id, []).append([round(ts, 1), x, y, z, floor, room, acc, method])
        events = self.db.events(since, now, limit=5000)
        return {"since": since, "now": now, "tracks": tracks, "events": events}


def categories_all() -> tuple[str, ...]:
    from .models import CATEGORIES

    return CATEGORIES
