import path from "node:path";
import { describe, expect, it } from "vitest";
import { resolveSceneFile, validateRooms } from "../server/scenes";
import { damp, easeInOutCubic, headingFromYaw } from "../src/lib/math";
import { dprFor, stepQuality } from "../src/lib/quality";

describe("scene file server", () => {
  const root = path.resolve("/srv/scenes");
  it("serves only scenes/<name>/web", () => {
    expect(resolveSceneFile(root, "demo", "scene.json")).toBe(path.join(root, "demo", "web", "scene.json"));
    expect(resolveSceneFile(root, "demo", "..%2Fraw%2Fground_truth.json")).toBeNull();
    expect(resolveSceneFile(root, "demo", "../train/splat.ply")).toBeNull();
    expect(resolveSceneFile(root, "..", "scene.json")).toBeNull();
    expect(resolveSceneFile(root, "demo", "%E0%A4%A")).toBeNull(); // malformed escape
  });

  it("validates rooms before writing scene.json", () => {
    expect(validateRooms([{ id: "a", name: " Kitchen ", floor: 0, polygon: [[0, 0], [1, 0], [1, 1]] }])[0].name)
      .toBe("Kitchen");
    expect(() => validateRooms([{ id: "a", name: "x", floor: 0, polygon: [[0, 0], [1, 0]] }])).toThrow();
    expect(() => validateRooms([{ id: "a", name: "x", floor: 0, polygon: [[0, 0], [1, "a"], [1, 1]] }])).toThrow();
    expect(() => validateRooms({})).toThrow();
  });
});

describe("helpers", () => {
  it("quality presets clamp the pixel ratio", () => {
    expect(dprFor("ultra", 3)).toBe(2);
    expect(dprFor("high", 1)).toBe(1);
    expect(dprFor("low", 3)).toBe(1);
    expect(stepQuality("low", -1)).toBe("low");
    expect(stepQuality("high", -1)).toBe("medium");
  });

  it("compass heading: 0 = facing -Z, 90 = facing +X", () => {
    expect(headingFromYaw(0)).toBeCloseTo(0);
    expect(headingFromYaw(-Math.PI / 2)).toBeCloseTo(90);
    expect(headingFromYaw(Math.PI / 2)).toBeCloseTo(270);
  });

  it("easing and damping", () => {
    expect(easeInOutCubic(0)).toBe(0);
    expect(easeInOutCubic(1)).toBe(1);
    expect(easeInOutCubic(0.5)).toBeCloseTo(0.5);
    const a = damp(0, 10, 5, 1 / 60);
    const b = damp(damp(0, 10, 5, 1 / 120), 10, 5, 1 / 120);
    expect(a).toBeCloseTo(b, 10); // frame-rate independent
  });
});
