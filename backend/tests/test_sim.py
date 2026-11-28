"""End to end on the simulated home: ESPresense messages -> fingerprints -> trilateration + Kalman.

Two radio environments:
  IDEAL      the locator's path-loss model is right (only 2.5 dB noise): tests the estimator itself
  realistic  6 dB per wall, a 15 dB slab, +/-3 dB node bias, a different exponent: what to expect
             from an uncalibrated install
"""
import math

import numpy as np

from spectra_server.sim import IDEAL, Radio, Simulation, room_of

PHONE = "ble:irk:6a3e5c0f9b2d4e17a8c1f0e2d3b4a596"
ROOM_NAMES = {"living": "Living room", "kitchen": "Kitchen", "hall": "Hall", "bedroom": "Bedroom", "study": "Study"}


def run(hub, clock, seconds: float, radio: Radio):
    sim = Simulation(hub, clock(), radio=radio)
    errors, floors, rooms = [], [], []
    for i in range(int(seconds / 0.25)):
        t = clock.advance(0.25)
        sim.step(t)
        if i % 2 == 0:
            hub.tick_locate(t)
            hub.flush_live(t)
        if i % 20 == 0:
            hub.tick_presence(t)
            hub.flush(t)
        dev = hub.devices.get(PHONE)
        if dev and dev.position and dev.position.method == "trilateration" and t - sim.now0 > 10:
            x, y, z, f = sim.truth(PHONE, t)
            errors.append(math.hypot(dev.position.x - x, dev.position.z - z))
            floors.append(dev.position.floor == f)
            truth_room = ROOM_NAMES.get(room_of(x, z, f))
            if truth_room:
                rooms.append(hub.room_names.get(dev.position.room or "") == truth_room)
    return sim, np.array(errors), np.array(floors), np.array(rooms)


def test_estimator_with_matching_model(hub, clock):
    _, errors, floors, rooms = run(hub, clock, 300, IDEAL)
    assert len(errors) > 400
    print(f"\nIDEAL: median {np.median(errors):.2f} m, p90 {np.percentile(errors, 90):.2f} m, "
          f"floor {floors.mean():.0%}, room {rooms.mean():.0%}")
    assert np.median(errors) < 1.2
    assert np.percentile(errors, 90) < 2.6
    assert floors.mean() > 0.9


def test_realistic_house(hub, clock):
    sim, errors, floors, rooms = run(hub, clock, 420, Radio())
    print(f"\nrealistic: median {np.median(errors):.2f} m, p90 {np.percentile(errors, 90):.2f} m, "
          f"floor {floors.mean():.0%}, room {rooms.mean():.0%}")
    assert len(errors) > 500
    assert np.median(errors) < 2.6
    assert np.percentile(errors, 90) < 4.8
    assert floors.mean() > 0.9
    assert rooms.mean() > 0.6

    beacon = hub.devices["ble:iBeacon:e2c56db5-dffb-48d2-b060-d0f5a71096e0-1-7"]
    assert hub.room_names[beacon.position.room] == "Kitchen"  # through walls, the room is what's reliable
    assert beacon.activity < 0.4  # sitting still is not activity

    passerby = hub.devices["ble:apple:1007:11-4"]
    assert passerby.identity == "fingerprint"
    assert passerby.position is None or passerby.position.room is None  # never "in the kitchen"

    neighbour = hub.devices["ble:md:0075:26"]
    assert neighbour.position.outside or (neighbour.position.method == "near" and neighbour.position.room is None)

    tile = hub.devices["ble:tile:d6f1c2a3b4e5"]
    assert tile.position.method == "room"

    # The linked Wi-Fi phone follows the BLE phone.
    wifi_phone = next(d for d in hub.devices.values() if d.ip == "192.168.1.61")
    assert wifi_phone.position.method == "linked"
    assert wifi_phone.position.x == hub.devices[PHONE].position.x

    # Alerts: the guest's phone (Wi-Fi, after 50 s) and the headphones (BLE, after 120 s); never the passer-by.
    alerts = [m["device"]["name"] for m in hub.published if m["t"] == "device-new"]
    assert "Galaxy-S24" in alerts and "WH-1000XM5" in alerts
    assert not any("Apple" in a for a in alerts)

    # History was written for the timeline and the signal graph.
    tl = hub.timeline(1)
    assert len(tl["tracks"][PHONE]) > 50
    hist = hub.history(PHONE, 1)
    assert set(hist["signal"]) >= {"living_room", "hall"}
    assert hist["activity"]


def test_pinning_calibrates_nodes(hub, clock):
    sim = Simulation(hub, clock())
    beacon = "ble:iBeacon:e2c56db5-dffb-48d2-b060-d0f5a71096e0-1-7"
    tile = "ble:tile:d6f1c2a3b4e5"
    for _ in range(8):
        sim.step(clock.advance(0.25))
    hub.pin_device(beacon, -4.8, 1.0, -0.8, 0)
    hub.pin_device(tile, -2.0, 0.9, 3.0, 0)
    for i in range(4 * 600):
        t = clock.advance(0.25)
        sim.step(t)
        if i % 2 == 0:
            hub.tick_locate(t)
        if i % 20 == 0:
            hub.flush(t)
    hub.calibrate()
    kitchen = hub.nodes["kitchen"]
    assert kitchen.meta["calibration"]["samples"] >= 8
    assert kitchen.exponent is not None
    assert hub.devices[beacon].position.method == "pin"
