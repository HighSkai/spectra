import { describe, expect, it } from "vitest";
import { DEFAULT_FILTERS, markerAlpha, positionAt, pulseHz, signalStrength, spread, visible } from "../src/live/logic";
import type { Device, TrackPoint } from "../src/live/types";

function device(over: Partial<Device> = {}): Device {
  return {
    id: "wifi:aa", kind: "wifi", name: "TV", customName: null, names: {}, mac: "aa", ip: "192.168.1.23", vendor: "Google",
    model: null, category: "tv", identity: "identified", owner: "unknown", hidden: false, blocked: false, linkId: null,
    pin: null, roomHint: null, notes: "", firstSeen: 0, lastSeen: 0, online: true, sources: [], services: [],
    fingerprint: null, macs: [], netpulse: null, rssi: null, nodes: {}, activity: 0.5,
    position: { x: 0, y: 1, z: 0, floor: 0, room: "r", roomName: "Living room", accuracy: 1, method: "trilateration", outside: false },
    ...over,
  };
}

describe("timeline interpolation", () => {
  const track: TrackPoint[] = [
    [100, 0, 1, 0, 0, "a", 1, "trilateration"],
    [110, 10, 1, 0, 0, "b", 1, "trilateration"],
    [120, 10, 4, 0, 1, "c", 1, "trilateration"],
    [600, 0, 1, 0, 0, "a", 1, "pin"],
  ];
  it("interpolates on a floor and snaps across floors", () => {
    expect(positionAt(track, 105)![1]).toBeCloseTo(5);
    expect(positionAt(track, 114)![4]).toBe(0);
    expect(positionAt(track, 116)![4]).toBe(1);
  });
  it("hides devices during gaps and before they were seen", () => {
    expect(positionAt(track, 50)).toBeNull();
    expect(positionAt(track, 400)).toBeNull(); // 480 s gap: it was away
    expect(positionAt(track, 200)).not.toBeNull(); // still within 150 s of the last sighting
    expect(positionAt(track, 700)![7]).toBe("pin");
    expect(positionAt(undefined, 100)).toBeNull();
  });
});

describe("filters", () => {
  it("hides outside devices and faint fingerprints by default", () => {
    expect(visible(device(), DEFAULT_FILTERS)).toBe(true);
    const outside = device({ position: { ...device().position!, outside: true } });
    expect(visible(outside, DEFAULT_FILTERS)).toBe(false);
    expect(visible(outside, { ...DEFAULT_FILTERS, showOutside: true })).toBe(true);
    const faint = device({ identity: "fingerprint", position: { ...device().position!, method: "near" } });
    expect(visible(faint, DEFAULT_FILTERS)).toBe(false);
    expect(visible({ ...faint, owner: "mine" }, DEFAULT_FILTERS)).toBe(true);
  });
  it("searches names, vendors, IPs and rooms", () => {
    const f = { ...DEFAULT_FILTERS, query: "living" };
    expect(visible(device(), f)).toBe(true);
    expect(visible(device(), { ...DEFAULT_FILTERS, query: "192.168.1.23" })).toBe(true);
    expect(visible(device(), { ...DEFAULT_FILTERS, query: "kitchen" })).toBe(false);
    expect(visible(device(), { ...DEFAULT_FILTERS, kind: "ble" })).toBe(false);
  });
});

describe("marker look", () => {
  it("pulses with activity, stops when offline, dims when idle", () => {
    expect(pulseHz(device({ activity: 1 }))).toBeGreaterThan(pulseHz(device({ activity: 0 })));
    expect(pulseHz(device({ online: false }))).toBe(0);
    expect(markerAlpha(device({ activity: 0 }))).toBeLessThan(markerAlpha(device({ activity: 0.5 })));
    expect(markerAlpha(device({ online: false }))).toBeLessThan(markerAlpha(device({ activity: 0 })));
  });
  it("maps RSSI to ring reach", () => {
    expect(signalStrength(device({ kind: "ble", rssi: -100 }))).toBe(0);
    expect(signalStrength(device({ kind: "ble", rssi: -40 }))).toBe(1);
    expect(signalStrength(device({ kind: "ble", rssi: -70 }))).toBeCloseTo(0.5);
  });
  it("spreads devices that share a room centre", () => {
    const a = spread("x", 0, 2);
    const b = spread("y", 1, 2);
    expect(Math.hypot(...a)).toBeCloseTo(0.9);
    expect(Math.hypot(a[0] - b[0], a[1] - b[1])).toBeGreaterThan(1.5);
  });
});
