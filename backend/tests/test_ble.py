import json
import math

import numpy as np

from spectra_server.ble.espresense import DeviceReport, Status, Telemetry, parse
from spectra_server.ble.fingerprint import classify
from spectra_server.ble.locate import Kalman2D, Locator, fit_node, rssi_to_distance, trilaterate
from spectra_server.models import Device, Node, Reading


def test_fingerprints():
    assert classify("irk:00112233445566778899aabbccddeeff").identity == "identified"
    apple = classify("apple:1005:9-26")
    assert apple.identity == "fingerprint" and apple.label == "Unidentified Apple device"
    assert "0x10" in apple.hint
    beacon = classify("iBeacon:e2c56db5-dffb-48d2-b060-d0f5a71096e0-1-7")
    assert beacon.category == "beacon" and beacon.label == "iBeacon 1/7"
    assert classify("node:kitchen") is None
    assert classify("md:4c00:12").vendor == "Apple"  # either byte order of the company id
    assert classify("md:004c:12").vendor == "Apple"
    assert classify("tile:d6f1c2a3b4e5").category == "tracker"
    assert classify("my-phone").identity == "identified"  # an ESPresense alias
    assert classify("name:wh-1000xm5", "WH-1000XM5").category == "wearable"
    assert classify("weird:thing").identity == "fingerprint"


def test_parse_messages():
    rep = parse("espresense/devices/irk:abc/kitchen",
                json.dumps({"id": "irk:abc", "rssi": -71.5, "rssi@1m": -59, "mac": "AABBCCDDEEFF", "name": " Phone "}).encode())
    assert isinstance(rep, DeviceReport)
    assert (rep.node, rep.id, rep.rssi, rep.rssi1m, rep.mac, rep.name) == ("kitchen", "irk:abc", -71.5, -59, "aabbccddeeff", "Phone")
    assert parse("espresense/devices/x/kitchen", b'{"rssi": "loud"}') is None
    assert parse("espresense/devices/x/kitchen", b'{"rssi": -300}') is None
    assert parse("espresense/devices/x/kitchen", b"not json") is None
    assert parse("other/devices/x/kitchen", b'{"rssi": -70}') is None
    assert parse("espresense/devices/x/kitchen", b"{" + b" " * 9000 + b"}") is None
    assert isinstance(parse("espresense/rooms/kitchen/telemetry", b'{"ip": "192.168.1.9"}'), Telemetry)
    st = parse("espresense/rooms/kitchen/status", b"offline")
    assert isinstance(st, Status) and st.online is False


def test_trilateration_exact():
    nodes = np.array([[0, 1, 0], [8, 1, 0], [8, 1, 6], [0, 1, 6]], float)
    truth = np.array([2.5, 1.0, 4.0])
    dist = np.linalg.norm(nodes - truth, axis=1)
    xz, cov, rms = trilaterate(nodes, dist, np.full(4, 0.5), 1.0, (4.0, 3.0))
    assert np.allclose(xz, [2.5, 4.0], atol=0.01)
    assert rms < 0.01 and np.all(np.linalg.eigvalsh(cov) > 0)


def test_kalman_smooths_noise():
    rng = np.random.default_rng(3)
    truth = np.array([1.0, -2.0])
    kf = None
    raw_err, kf_err = [], []
    for i in range(80):
        z = truth + rng.normal(0, 0.8, 2)
        if kf is None:
            kf = Kalman2D.start(z, np.eye(2) * 0.64, 0.0)
        else:
            kf.predict(i * 0.5)
            kf.update(z, np.eye(2) * 0.64)
        if i > 20:
            raw_err.append(np.linalg.norm(z - truth))
            kf_err.append(np.linalg.norm(kf.pos - truth))
    assert np.mean(kf_err) < 0.75 * np.mean(raw_err)  # tuned to follow a walking person, so it smooths moderately


def test_fit_node_recovers_path_loss():
    rng = np.random.default_rng(5)
    offset, n = 3.0, 2.6
    samples = []
    for _ in range(200):
        d = rng.uniform(1.0, 9.0)
        samples.append((d, -offset - 10 * n * math.log10(d) + rng.normal(0, 1.5)))
    fit = fit_node(samples)
    assert abs(fit["offset"] - offset) < 0.8 and abs(fit["exponent"] - n) < 0.2
    assert fit["fitted"] == "offset+exponent"
    near = [(2.0, -offset - 10 * 3.0 * math.log10(2.0)) for _ in range(20)]  # one distance: offset only
    fit = fit_node(near)
    assert fit["fitted"] == "offset" and abs(fit["offset"] - offset) < 0.01
    assert fit_node(samples[:3]) is None


def test_distance_model_round_trip():
    assert abs(rssi_to_distance(-59 - 30, -59, 0, 3.0) - 10.0) < 1e-6
    assert rssi_to_distance(-20, -59) == 0.2  # clamped


def test_room_level_and_near(house):
    loc = Locator(house)
    living = next(r for r in house.rooms if r.name == "Living room")
    node = Node("living_room", 0, 0, x=5.6, y=1.2, z=3.6, floor=0)
    dev = Device("ble:x", "ble", 0, 0)
    dev.readings["living_room"] = Reading(-60.0, 100.0, -59.0)  # about 1 m away
    pos = loc.estimate(dev, {"living_room": node}, 100.0)
    assert pos.method == "room" and pos.room == living.id
    dev.readings["living_room"] = Reading(-88.0, 100.0, -59.0)  # ~9 m: probably not in that room
    pos = loc.estimate(dev, {"living_room": node}, 100.0)
    assert pos.method == "near" and pos.room is None and pos.accuracy > 5
    dev.readings["living_room"] = Reading(-60.0, 50.0, -59.0)  # stale
    assert loc.estimate(dev, {"living_room": node}, 100.0) is None
