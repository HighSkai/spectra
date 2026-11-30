/**
 * Picking and snapping on the full-resolution LiDAR mesh (BVH-accelerated).
 *
 * A raw click lands wherever the ray meets the triangles, which on a LiDAR mesh includes a few
 * millimetres of noise and rounded corners. The snaps undo that where the geometry allows:
 *   plane   fit a plane to the surface patch around the click and put the point on it
 *   edge    find two surfaces meeting near the click and put the point on their intersection line
 *   corner  three surfaces: their intersection point (a room corner, the corner of a table)
 *   vertex  the nearest mesh vertex (useful on clean, modelled meshes; off by default)
 */
import * as THREE from "three";
import { MeshBVH } from "three-mesh-bvh";
import { closestOnLine, dist, dot, fitPlane, intersect3, intersectPlanes, norm, pointToPlane, projectToPlane } from "../lib/measure";
import type { Plane, PickPoint, SectionBox, Vec3 } from "../types";

export interface Hit {
  point: Vec3;
  normal: Vec3; // facing the viewer
  face: number;
}

interface Tri {
  c: Vec3;
  n: Vec3;
  area: number;
  v: [Vec3, Vec3, Vec3];
}

const _tri = new THREE.Vector3();
const _p = new THREE.Vector3();
const _box = new THREE.Box3();

const v3 = (v: THREE.Vector3): Vec3 => [v.x, v.y, v.z];

export class MeasureMesh {
  readonly bvh: MeshBVH;
  /** While the section box is on, snapping only sees surfaces inside it. */
  clip: THREE.Box3 | null = null;
  readonly position: THREE.BufferAttribute;
  readonly index: THREE.BufferAttribute | null;

  /** `geometry` must already be in world coordinates. */
  constructor(readonly geometry: THREE.BufferGeometry) {
    this.bvh = new MeshBVH(geometry);
    this.position = geometry.attributes.position as THREE.BufferAttribute;
    this.index = geometry.index;
  }

  get triangles(): number {
    return (this.index ? this.index.count : this.position.count) / 3;
  }

  vertex(face: number, k: number): Vec3 {
    const i = this.index ? this.index.getX(face * 3 + k) : face * 3 + k;
    return [this.position.getX(i), this.position.getY(i), this.position.getZ(i)];
  }

  /** First hit along the ray (inside the section box when it is on). */
  raycast(ray: THREE.Ray, section?: SectionBox | null): Hit | null {
    let hit: THREE.Intersection | null | undefined;
    if (section?.enabled) {
      _box.min.set(...section.min).addScalar(-0.001);
      _box.max.set(...section.max).addScalar(0.001);
      const hits = this.bvh.raycast(ray, THREE.DoubleSide).filter((h) => _box.containsPoint(h.point));
      hits.sort((a, b) => a.distance - b.distance);
      hit = hits[0];
    } else {
      hit = this.bvh.raycastFirst(ray, THREE.DoubleSide);
    }
    if (!hit || hit.faceIndex == null) return null;
    const a = this.vertex(hit.faceIndex, 0);
    const b = this.vertex(hit.faceIndex, 1);
    const c = this.vertex(hit.faceIndex, 2);
    let n = norm(crossv(subv(b, a), subv(c, a)));
    if (dot(n, v3(ray.direction)) > 0) n = [-n[0], -n[1], -n[2]];
    return { point: v3(hit.point), normal: n, face: hit.faceIndex };
  }

  /** Triangles with any part within `radius` of p. */
  neighborhood(p: Vec3, radius: number, max = 6000): Tri[] {
    const out: Tri[] = [];
    _p.set(...p);
    const r2 = radius * radius;
    this.bvh.shapecast({
      intersectsBounds: (box) => box.distanceToPoint(_p) <= radius,
      intersectsTriangle: (tri) => {
        tri.closestPointToPoint(_p, _tri);
        if (_tri.distanceToSquared(_p) > r2) return false;
        if (this.clip && !this.clip.containsPoint(_tri)) return false;
        const a = v3(tri.a);
        const b = v3(tri.b);
        const c = v3(tri.c);
        const cr = crossv(subv(b, a), subv(c, a));
        const area = 0.5 * Math.hypot(cr[0], cr[1], cr[2]);
        if (area < 1e-10) return false;
        out.push({ c: [(a[0] + b[0] + c[0]) / 3, (a[1] + b[1] + c[1]) / 3, (a[2] + b[2] + c[2]) / 3], n: norm(cr), area, v: [a, b, c] });
        return out.length >= max;
      },
    });
    return out;
  }

  /**
   * Triangles around p, growing the radius until there are enough to fit surfaces to: phone
   * LiDAR meshes have triangles a few centimetres across, so a fixed small radius can catch
   * only one or two.
   */
  gather(p: Vec3, radius: number, minTris = 24, maxRadius = 0.35): { tris: Tri[]; radius: number } {
    let r = radius;
    let tris = this.neighborhood(p, r);
    while (tris.length < minTris && r < maxRadius) {
      r = Math.min(maxRadius, r * 1.6);
      tris = this.neighborhood(p, r);
    }
    return { tris, radius: r };
  }

  /** Plane through the patch of surface around p that faces like `n` (outliers trimmed twice). */
  fitPatch(p: Vec3, n: Vec3, radius: number, maxAngleDeg = 22, tris?: Tri[]): Plane | null {
    const cosT = Math.cos((maxAngleDeg * Math.PI) / 180);
    let r = radius;
    if (!tris) ({ tris, radius: r } = this.gather(p, radius, 12, Math.max(radius, 0.3)));
    let sel = tris.filter((t) => Math.abs(dot(t.n, n)) >= cosT);
    if (!sel.length) return null; // one triangle is enough: on a clean mesh it is the plane
    let plane = planeOf(sel);
    for (let k = 0; k < 2; k++) {
      const tol = 2.5 * plane.rms + 0.002;
      const kept = sel.filter((t) => Math.abs(pointToPlane(t.c, plane)) <= tol);
      if (!kept.length || kept.length === sel.length) break;
      sel = kept;
      plane = planeOf(sel);
    }
    const nn: Vec3 = dot(plane.n, n) < 0 ? [-plane.n[0], -plane.n[1], -plane.n[2]] : plane.n;
    return { n: nn, c: plane.c, rms: plane.rms, count: sel.length, radius: r };
  }

  /** Surfaces meeting near p: up to three planes, from clusters of similarly facing triangles. */
  surfacesNear(p: Vec3, radius: number): Plane[] {
    const { tris, radius: r } = this.gather(p, radius, 30);
    if (tris.length < 2) return [];
    const total = tris.reduce((s, t) => s + t.area, 0);
    const clusters: { n: Vec3; area: number; tris: Tri[] }[] = [];
    const cos15 = Math.cos((15 * Math.PI) / 180);
    for (const t of [...tris].sort((a, b) => b.area - a.area)) {
      const c = clusters.find((k) => Math.abs(dot(k.n, t.n)) >= cos15);
      if (c) {
        const s = dot(c.n, t.n) < 0 ? -1 : 1;
        c.n = norm([c.n[0] * c.area + t.n[0] * t.area * s, c.n[1] * c.area + t.n[1] * t.area * s, c.n[2] * c.area + t.n[2] * t.area * s]);
        c.area += t.area;
        c.tris.push(t);
      } else clusters.push({ n: t.n, area: t.area, tris: [t] });
    }
    // A surface counts if it has a few triangles, or one big one (clean, modelled meshes).
    const big = clusters.filter((c) => c.area >= 0.04 * total && (c.tris.length >= 2 || c.area >= (0.5 * r) ** 2))
      .sort((a, b) => b.area - a.area);
    const planes: Plane[] = [];
    for (const c of big) {
      const pl = this.fitPatch(c.tris[0].c, c.n, r, 15, c.tris);
      if (!pl) continue;
      if (planes.every((q) => Math.abs(dot(q.n, pl.n)) < Math.cos((30 * Math.PI) / 180))) planes.push(pl);
      if (planes.length === 3) break;
    }
    return planes;
  }

  /**
   * Snap a hit. `pxWorld` is the size of one screen pixel at the hit's depth, so snap radii are
   * the same on screen at any zoom.
   */
  snap(hit: Hit, pxWorld: number, opts: { vertex: boolean; edge: boolean; plane: boolean; planeRadius?: number }): PickPoint {
    const p = hit.point;
    const n = hit.normal;
    if (opts.vertex) {
      let best: Vec3 | null = null;
      let bd = 10 * pxWorld;
      for (let k = 0; k < 3; k++) {
        const v = this.vertex(hit.face, k);
        const d = dist(v, p);
        if (d < bd) {
          bd = d;
          best = v;
        }
      }
      if (best) return { p: best, n, snap: "vertex", sigma: 0.0005 };
    }
    if (opts.edge) {
      const r = clamp(16 * pxWorld, 0.03, 0.3);
      const planes = this.surfacesNear(p, r);
      if (planes.length === 3) {
        const q = intersect3(planes[0], planes[1], planes[2]);
        if (q && dist(q, p) <= r) return { p: q, n, snap: "corner", sigma: planeSigma(planes) };
      }
      if (planes.length >= 2) {
        const line = intersectPlanes(planes[0], planes[1], p);
        if (line) {
          const q = closestOnLine(p, line.p, line.d);
          if (dist(q, p) <= Math.min(r, 9 * pxWorld + 0.005)) return { p: q, n, snap: "edge", sigma: planeSigma(planes.slice(0, 2)) };
        }
      }
    }
    if (opts.plane) {
      const r = opts.planeRadius ?? clamp(18 * pxWorld, 0.04, 0.25);
      const plane = this.fitPatch(p, n, r);
      if (plane) {
        return { p: projectToPlane(p, plane), n: plane.n, snap: "plane", sigma: plane.rms / Math.sqrt(plane.count), plane };
      }
    }
    return { p, n, snap: "surface", sigma: 0.002 };
  }

  /** First surface straight below p (for the height tool). */
  below(p: Vec3, section?: SectionBox | null): Hit | null {
    const ray = new THREE.Ray(new THREE.Vector3(p[0], p[1] - 0.01, p[2]), new THREE.Vector3(0, -1, 0));
    return this.raycast(ray, section);
  }
}

function planeOf(tris: Tri[]): { n: Vec3; c: Vec3; rms: number } {
  const pts: Vec3[] = [];
  const w: number[] = [];
  for (const t of tris) {
    pts.push(t.c, t.v[0], t.v[1], t.v[2]);
    w.push(t.area * 2, t.area, t.area, t.area);
  }
  return fitPlane(pts, w);
}

function planeSigma(planes: Plane[]): number {
  return Math.hypot(...planes.map((q) => q.rms / Math.sqrt(Math.max(q.count, 1))));
}

function clamp(v: number, lo: number, hi: number) {
  return Math.min(hi, Math.max(lo, v));
}

function subv(a: Vec3, b: Vec3): Vec3 {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
}

function crossv(a: Vec3, b: Vec3): Vec3 {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
}
