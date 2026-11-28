import * as THREE from "three";
import { type Collider, DEFAULT_WALK } from "../lib/collision";
import { polygonCentroid } from "../lib/rooms";
import type { SceneManifest } from "../types";

/** A standing spot on `floorId`, as close as possible to (x, z). */
export function findSpawn(collider: Collider, m: SceneManifest, floorId: number, x?: number, z?: number): THREE.Vector3 {
  const floor = m.floors.find((f) => f.id === floorId) ?? m.floors[0];
  const b = m.bounds!;
  const cx = (b.min[0] + b.max[0]) / 2;
  const cz = (b.min[2] + b.max[2]) / 2;
  const ox = x ?? cx;
  const oz = z ?? cz;
  const cands: [number, number][] = [[ox, oz]];
  for (const r of m.rooms) if (r.floor === floor.id) cands.push(polygonCentroid(r.polygon));
  const grid: [number, number][] = [];
  for (let gx = b.min[0] + 0.5; gx <= b.max[0] - 0.5; gx += 0.75) {
    for (let gz = b.min[2] + 0.5; gz <= b.max[2] - 0.5; gz += 0.75) grid.push([gx, gz]);
  }
  grid.sort((a, c) => Math.hypot(a[0] - ox, a[1] - oz) - Math.hypot(c[0] - ox, c[1] - oz));
  cands.push(...grid);

  const from = floor.ceiling - 0.15;
  const feet = new THREE.Vector3();
  for (const [px, pz] of cands) {
    const g = collider.groundBelow(px, from, pz, floor.ceiling - floor.elevation + 0.5);
    if (g === null || Math.abs(g - floor.elevation) > 0.3) continue; // table tops, sofas, the floor below
    feet.set(px, g, pz);
    if (collider.fits(feet, DEFAULT_WALK)) return feet;
  }
  return new THREE.Vector3(ox, floor.elevation, oz);
}
