import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { describe, expect, it } from "vitest";
import { Collider, DEFAULT_WALK, WalkBody } from "../src/lib/collision";
import { sliceAtHeight } from "../src/lib/floorplan";

/** 4 m x 4 m room (x, z in [-2, 2]), 2.7 m tall, single-sided walls like a scan, with a 0.2 m step by the +x wall. */
function room(): THREE.BufferGeometry {
  const parts: THREE.BufferGeometry[] = [];
  const add = (g: THREE.BufferGeometry, m: THREE.Matrix4) => parts.push(g.applyMatrix4(m).toNonIndexed());
  const plane = (w: number, h: number) => new THREE.PlaneGeometry(w, h);
  add(plane(4, 4), new THREE.Matrix4().makeRotationX(-Math.PI / 2)); // floor y=0
  add(plane(4, 2.7), new THREE.Matrix4().makeRotationY(Math.PI / 2).setPosition(-2, 1.35, 0));
  add(plane(4, 2.7), new THREE.Matrix4().makeRotationY(-Math.PI / 2).setPosition(2, 1.35, 0));
  add(plane(4, 2.7), new THREE.Matrix4().setPosition(0, 1.35, -2));
  add(plane(4, 2.7), new THREE.Matrix4().makeRotationY(Math.PI).setPosition(0, 1.35, 2));
  add(new THREE.BoxGeometry(1, 0.2, 4), new THREE.Matrix4().setPosition(1.5, 0.1, 0)); // step x in [1, 2]
  return mergeGeometries(parts)!;
}

function walk(body: WalkBody, seconds: number, wx: number, wz: number) {
  for (let t = 0; t < seconds; t += 1 / 60) body.step(1 / 60, wx, wz);
}

describe("walk physics", () => {
  const collider = new Collider(room());

  it("stops at a wall, one body radius away", () => {
    const body = new WalkBody(collider);
    body.place(0, 0, 0);
    walk(body, 4, 0, -DEFAULT_WALK.walkSpeed); // walk toward -z
    expect(body.feet.z).toBeGreaterThan(-2 + DEFAULT_WALK.radius - 0.02);
    expect(body.feet.z).toBeLessThan(-2 + DEFAULT_WALK.radius + 0.05);
  });

  it("does not tunnel through a thin wall when running", () => {
    const body = new WalkBody(collider);
    body.place(0, 0, 0);
    walk(body, 4, -DEFAULT_WALK.runSpeed, 0);
    expect(body.feet.x).toBeGreaterThan(-2);
  });

  it("steps up onto a low step and keeps the eye height locked to it", () => {
    const body = new WalkBody(collider);
    body.place(0, 0, 0);
    walk(body, 4, DEFAULT_WALK.walkSpeed, 0);
    expect(body.feet.x).toBeGreaterThan(1.6); // crossed onto the step, stopped by the +x wall
    expect(body.feet.y).toBeCloseTo(0.2, 2);
    expect(body.grounded).toBe(true);
  });

  it("falls under gravity and lands", () => {
    const body = new WalkBody(collider);
    body.place(-1, 2.0, 0);
    walk(body, 1.5, 0, 0);
    expect(body.feet.y).toBeCloseTo(0, 3);
    expect(body.grounded).toBe(true);
  });

  it("knows where a body fits", () => {
    expect(collider.fits(new THREE.Vector3(0, 0, 0))).toBe(true);
    expect(collider.fits(new THREE.Vector3(1.95, 0, 0))).toBe(false); // inside the wall's radius
  });

  it("slices a floor plan at wall height", () => {
    const g = room();
    const seg = sliceAtHeight(g.attributes.position.array as Float32Array, null, 1.1);
    expect(seg.length / 4).toBeGreaterThanOrEqual(4);
    for (let i = 0; i < seg.length; i += 2) {
      const onWall = Math.abs(Math.abs(seg[i]) - 2) < 1e-4 || Math.abs(Math.abs(seg[i + 1]) - 2) < 1e-4;
      expect(onWall).toBe(true);
    }
  });
});
