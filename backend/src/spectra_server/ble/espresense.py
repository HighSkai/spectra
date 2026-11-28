"""ESPresense MQTT messages: parsing, and the client that subscribes to them.

Topics (prefix fixed to `espresense` by the firmware):
  espresense/devices/<device id>/<room>   per-device JSON, ~1/s per node while the device is in range
  espresense/rooms/<room>/telemetry       node health JSON
  espresense/rooms/<room>/status          "online" / "offline" (the node's last will)

Spectra only reads. It never publishes settings to the nodes.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
from dataclasses import dataclass

log = logging.getLogger("spectra.mqtt")

MAX_PAYLOAD = 8192
_SAFE = re.compile(r"[^A-Za-z0-9:._@-]")


@dataclass
class DeviceReport:
    node: str
    id: str
    rssi: float
    rssi1m: float | None
    distance: float | None
    mac: str | None
    name: str | None
    interval_ms: float | None


@dataclass
class Telemetry:
    node: str
    data: dict


@dataclass
class Status:
    node: str
    online: bool


Message = DeviceReport | Telemetry | Status


def safe_id(text: str) -> str:
    return _SAFE.sub("_", text)[:96]


def _num(value, lo: float, hi: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    v = float(value)
    return v if lo <= v <= hi else None


def parse(topic: str, payload: bytes, prefix: str = "espresense") -> Message | None:
    if len(payload) > MAX_PAYLOAD:
        return None
    parts = topic.split("/")
    if len(parts) != 4 or parts[0] != prefix:
        return None
    _, kind, a, b = parts
    if kind == "devices":
        try:
            data = json.loads(payload)
        except (ValueError, UnicodeDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        rssi = _num(data.get("rssi"), -127, 10)
        if rssi is None:
            return None
        mac = data.get("mac")
        mac = mac.lower() if isinstance(mac, str) and re.fullmatch(r"[0-9a-fA-F]{12}", mac) else None
        name = data.get("name")
        name = name.strip()[:64] if isinstance(name, str) and name.strip() else None
        return DeviceReport(
            node=safe_id(b), id=safe_id(str(data.get("id") or a)), rssi=rssi,
            rssi1m=_num(data.get("rssi@1m"), -110, 0), distance=_num(data.get("distance"), 0, 200),
            mac=mac, name=name, interval_ms=_num(data.get("int"), 0, 600000),
        )
    if kind == "rooms" and b == "telemetry":
        try:
            data = json.loads(payload)
        except (ValueError, UnicodeDecodeError):
            return None
        return Telemetry(safe_id(a), data) if isinstance(data, dict) else None
    if kind == "rooms" and b == "status":
        text = payload.decode("utf-8", "replace").strip().lower()
        if text in ("online", "offline"):
            return Status(safe_id(a), text == "online")
    return None


async def run(settings, hub) -> None:
    """Subscribe to the ESPresense topics and feed every message to the hub, reconnecting forever."""
    import aiomqtt

    prefix = settings.mqtt_prefix
    delay = 2.0
    while True:
        try:
            async with aiomqtt.Client(
                hostname=settings.mqtt_host, port=settings.mqtt_port, username=settings.mqtt_user,
                password=settings.mqtt_password, identifier=f"spectra-{secrets.token_hex(3)}", keepalive=30,
            ) as client:
                for t in (f"{prefix}/devices/+/+", f"{prefix}/rooms/+/telemetry", f"{prefix}/rooms/+/status"):
                    await client.subscribe(t)
                hub.set_status("mqtt", "ok", f"connected to {settings.mqtt_host}:{settings.mqtt_port}")
                delay = 2.0
                async for message in client.messages:
                    payload = message.payload if isinstance(message.payload, (bytes, bytearray)) else \
                        str(message.payload).encode()
                    parsed = parse(str(message.topic), bytes(payload), prefix)
                    if parsed is not None:
                        hub.handle_espresense(parsed)
        except asyncio.CancelledError:
            raise
        except NotImplementedError:
            hub.set_status("mqtt", "error", "this event loop can't run the MQTT client (Windows needs a selector loop)")
            return
        except Exception as exc:  # aiomqtt.MqttError, OSError, auth failures
            hub.set_status("mqtt", "error", f"{settings.mqtt_host}:{settings.mqtt_port}: {exc}")
            log.debug("mqtt: %s", exc)
        await asyncio.sleep(delay)
        delay = min(delay * 2, 60.0)
