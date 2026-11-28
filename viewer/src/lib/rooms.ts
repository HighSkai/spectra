import type { FloorInfo, Point2, Room } from "../types";

export function pointInPolygon(x: number, z: number, poly: Point2[]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, zi] = poly[i];
    const [xj, zj] = poly[j];
    if (zi > z !== zj > z && x < ((xj - xi) * (z - zi)) / (zj - zi) + xi) inside = !inside;
  }
  return inside;
}

export function polygonArea(poly: Point2[]): number {
  let a = 0;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    a += poly[j][0] * poly[i][1] - poly[i][0] * poly[j][1];
  }
  return a / 2;
}

/** Area-weighted centroid (falls back to the vertex mean for degenerate polygons). */
export function polygonCentroid(poly: Point2[]): Point2 {
  const a = polygonArea(poly);
  if (Math.abs(a) < 1e-9) {
    const n = poly.length || 1;
    return [poly.reduce((s, p) => s + p[0], 0) / n, poly.reduce((s, p) => s + p[1], 0) / n];
  }
  let cx = 0;
  let cz = 0;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const f = poly[j][0] * poly[i][1] - poly[i][0] * poly[j][1];
    cx += (poly[j][0] + poly[i][0]) * f;
    cz += (poly[j][1] + poly[i][1]) * f;
  }
  return [cx / (6 * a), cz / (6 * a)];
}

export function roomAt(rooms: Room[], floor: number, x: number, z: number): Room | null {
  let best: Room | null = null;
  let bestArea = Infinity;
  for (const r of rooms) {
    if (r.floor !== floor || !pointInPolygon(x, z, r.polygon)) continue;
    const area = Math.abs(polygonArea(r.polygon)); // smallest containing room wins (closet inside a bedroom)
    if (area < bestArea) {
      best = r;
      bestArea = area;
    }
  }
  return best;
}

/** The floor a point at height y stands on: the highest floor whose surface is at or below y (+tolerance). */
export function floorAt(floors: FloorInfo[], y: number, tolerance = 0.6): FloorInfo | null {
  let best: FloorInfo | null = null;
  for (const f of floors) {
    if (f.elevation <= y + tolerance && (!best || f.elevation > best.elevation)) best = f;
  }
  return best ?? floors[0] ?? null;
}

export function newRoomId(): string {
  return `room-${Math.random().toString(36).slice(2, 8)}`;
}
