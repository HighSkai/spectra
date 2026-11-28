"""The real aiomqtt client against a tiny in-process MQTT 3.1.1 broker (QoS 0 only)."""
import asyncio
import json
import struct

from spectra_server.ble import espresense


def _packet(kind: int, body: bytes) -> bytes:
    n, out = len(body), bytearray()
    while True:
        byte, n = n % 128, n // 128
        out.append(byte | (0x80 if n else 0))
        if not n:
            break
    return bytes([kind]) + bytes(out) + body


async def _read(reader) -> tuple[int, bytes]:
    head = (await reader.readexactly(1))[0]
    mult, length = 1, 0
    while True:
        b = (await reader.readexactly(1))[0]
        length += (b & 0x7F) * mult
        mult *= 128
        if not b & 0x80:
            break
    return head, await reader.readexactly(length)


class Broker:
    def __init__(self):
        self.filters: list[str] = []
        self.writer = None
        self.subscribed = asyncio.Event()

    async def handle(self, reader, writer):
        self.writer = writer
        try:
            while True:
                head, body = await _read(reader)
                kind = head >> 4
                if kind == 1:  # CONNECT
                    writer.write(b"\x20\x02\x00\x00")
                elif kind == 8:  # SUBSCRIBE
                    pid, i, granted = body[:2], 2, b""
                    while i < len(body):
                        (n,) = struct.unpack("!H", body[i:i + 2])
                        self.filters.append(body[i + 2:i + 2 + n].decode())
                        i += 2 + n + 1
                        granted += b"\x00"
                    writer.write(_packet(0x90, pid + granted))
                    if len(self.filters) >= 3:
                        self.subscribed.set()
                elif kind == 12:  # PINGREQ
                    writer.write(b"\xd0\x00")
                elif kind == 14:
                    break
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass

    async def publish(self, topic: str, payload: bytes) -> None:
        t = topic.encode()
        self.writer.write(_packet(0x30, struct.pack("!H", len(t)) + t + payload))
        await self.writer.drain()


def test_espresense_over_mqtt(hub):
    async def main():
        broker = Broker()
        server = await asyncio.start_server(broker.handle, "127.0.0.1", 0)
        hub.settings.mqtt_host, hub.settings.mqtt_port = "127.0.0.1", server.sockets[0].getsockname()[1]
        task = asyncio.create_task(espresense.run(hub.settings, hub))
        await asyncio.wait_for(broker.subscribed.wait(), 10)
        await broker.publish("espresense/devices/irk:abc/kitchen",
                             json.dumps({"id": "irk:abc", "rssi": -66.0, "rssi@1m": -59, "mac": "5c3a91be22f1"}).encode())
        await broker.publish("espresense/rooms/kitchen/telemetry", b'{"ip": "192.168.1.101", "uptime": 99}')
        await broker.publish("espresense/rooms/kitchen/status", b"online")
        for _ in range(100):
            if "ble:irk:abc" in hub.devices and hub.nodes.get("kitchen") and hub.nodes["kitchen"].meta.get("telemetry"):
                break
            await asyncio.sleep(0.05)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        server.close()
        return broker

    broker = asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
    assert set(broker.filters) == {"espresense/devices/+/+", "espresense/rooms/+/telemetry", "espresense/rooms/+/status"}
    dev = hub.devices["ble:irk:abc"]
    assert dev.readings["kitchen"].rssi == -66.0 and dev.mac == "5c:3a:91:be:22:f1"
    assert hub.nodes["kitchen"].meta["telemetry"]["ip"] == "192.168.1.101"
    assert hub.status["mqtt"]["state"] == "ok"
