/**
 * Measurement maths, kept free of three.js so it can be unit-tested exactly.
 *
 * Every result carries a 1-sigma uncertainty built from three parts:
 *   - each point's own pick uncertainty (how well the snap pinned it down on the mesh),
 *   - the scan's accuracy (iPhone LiDAR: a few millimetres at room range; a preference),
 *   - the scale uncertainty: 0.5 % of the length (1 sigma; ARKit LiDAR scale is typically within
 *     0.3-1 %) until the project is calibrated against a known length, then the calibration's own.
 * The UI shows ±2 sigma (about 95 %). These are estimates, not certified tolerances.
 */
import type { Calibration, Measurement, Plane, Vec3 } from "../types";

export const UNCALIBRATED_SCALE_SIGMA = 0.005;
export const TAPE_SIGMA = 0.0008; // m, reading a tape measure for the calibration reference

// ------------------------------------------------------------------ vectors

export const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
export const add = (a: Vec3, b: Vec3): Vec3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
export const scale = (a: Vec3, s: number): Vec3 => [a[0] * s, a[1] * s, a[2] * s];
export const dot = (a: Vec3, b: Vec3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const cross = (a: Vec3, b: Vec3): Vec3 => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
export const len = (a: Vec3) => Math.hypot(a[0], a[1], a[2]);
export const dist = (a: Vec3, b: Vec3) => len(sub(a, b));
export const norm = (a: Vec3): Vec3 => {
  const l = len(a);
  return l > 1e-15 ? [a[0] / l, a[1] / l, a[2] / l] : [0, 0, 0];
};
export const lerp = (a: Vec3, b: Vec3, t: number): Vec3 => [
  a[0] + (b[0] - a[0]) * t,
  a[1] + (b[1] - a[1]) * t,
  a[2] + (b[2] - a[2]) * t,
];
const RAD = 180 / Math.PI;

export function angleBetween(u: Vec3, v: Vec3): number {
  const c = dot(norm(u), norm(v));
  return Math.acos(Math.max(-1, Math.min(1, c))) * RAD;
}

// ------------------------------------------------------------------ planes

/** Eigen-decomposition of a symmetric 3x3 matrix (Jacobi). Returns eigenvalues ascending + vectors. */
export function eigenSym3(m: number[][]): { values: number[]; vectors: Vec3[] } {
  const a = m.map((r) => r.slice());
  const v = [
    [1, 0, 0],
    [0, 1, 0],
    [0, 0, 1],
  ];
  for (let sweep = 0; sweep < 50; sweep++) {
    const off = a[0][1] ** 2 + a[0][2] ** 2 + a[1][2] ** 2;
    if (off < 1e-30) break;
    for (const [p, q] of [
      [0, 1],
      [0, 2],
      [1, 2],
    ]) {
      if (Math.abs(a[p][q]) < 1e-300) continue;
      const theta = (a[q][q] - a[p][p]) / (2 * a[p][q]);
      const t = Math.sign(theta || 1) / (Math.abs(theta) + Math.sqrt(theta * theta + 1));
      const c = 1 / Math.sqrt(t * t + 1);
      const s = t * c;
      for (let k = 0; k < 3; k++) {
        const akp = a[k][p];
        const akq = a[k][q];
        a[k][p] = c * akp - s * akq;
        a[k][q] = s * akp + c * akq;
      }
      for (let k = 0; k < 3; k++) {
        const apk = a[p][k];
        const aqk = a[q][k];
        a[p][k] = c * apk - s * aqk;
        a[q][k] = s * apk + c * aqk;
      }
      for (let k = 0; k < 3; k++) {
        const vkp = v[k][p];
        const vkq = v[k][q];
        v[k][p] = c * vkp - s * vkq;
        v[k][q] = s * vkp + c * vkq;
      }
    }
  }
  const order = [0, 1, 2].sort((i, j) => a[i][i] - a[j][j]);
  return {
    values: order.map((i) => a[i][i]),
    vectors: order.map((i) => [v[0][i], v[1][i], v[2][i]] as Vec3),
  };
}

/** Least-squares plane through points (optionally weighted). Normal is unit length. */
export function fitPlane(points: Vec3[], weights?: number[]): { n: Vec3; c: Vec3; rms: number } {
  let W = 0;
  const c: Vec3 = [0, 0, 0];
  points.forEach((p, i) => {
    const w = weights ? weights[i] : 1;
    W += w;
    c[0] += p[0] * w;
    c[1] += p[1] * w;
    c[2] += p[2] * w;
  });
  if (W <= 0) return { n: [0, 1, 0], c: [0, 0, 0], rms: Infinity };
  c[0] /= W;
  c[1] /= W;
  c[2] /= W;
  const C = [
    [0, 0, 0],
    [0, 0, 0],
    [0, 0, 0],
  ];
  points.forEach((p, i) => {
    const w = weights ? weights[i] : 1;
    const d = sub(p, c);
    for (let r = 0; r < 3; r++) for (let k = 0; k < 3; k++) C[r][k] += w * d[r] * d[k];
  });
  const { values, vectors } = eigenSym3(C);
  return { n: norm(vectors[0]), c, rms: Math.sqrt(Math.max(0, values[0]) / W) };
}

export function pointToPlane(p: Vec3, plane: { n: Vec3; c: Vec3 }): number {
  return dot(sub(p, plane.c), plane.n);
}

export function projectToPlane(p: Vec3, plane: { n: Vec3; c: Vec3 }): Vec3 {
  return sub(p, scale(plane.n, pointToPlane(p, plane)));
}

/** Line where two planes meet: point closest to `near` and the unit direction. Null if ~parallel. */
export function intersectPlanes(a: { n: Vec3; c: Vec3 }, b: { n: Vec3; c: Vec3 }, near: Vec3,
  minAngleDeg = 25): { p: Vec3; d: Vec3 } | null {
  const d = cross(a.n, b.n);
  const s = len(d);
  if (s < Math.sin(minAngleDeg / RAD)) return null;
  const dir = scale(d, 1 / s);
  // Solve for the point on both planes nearest `near`: three planes a, b and the one through near ⟂ dir.
  const p = intersect3({ n: a.n, c: a.c }, { n: b.n, c: b.c }, { n: dir, c: near });
  return p ? { p, d: dir } : null;
}

export function intersect3(a: { n: Vec3; c: Vec3 }, b: { n: Vec3; c: Vec3 }, c: { n: Vec3; c: Vec3 }): Vec3 | null {
  const da = dot(a.n, a.c);
  const db = dot(b.n, b.c);
  const dc = dot(c.n, c.c);
  const bc = cross(b.n, c.n);
  const det = dot(a.n, bc);
  if (Math.abs(det) < 1e-9) return null;
  const ca = cross(c.n, a.n);
  const ab = cross(a.n, b.n);
  return scale(add(add(scale(bc, da), scale(ca, db)), scale(ab, dc)), 1 / det);
}

export function closestOnLine(p: Vec3, origin: Vec3, dir: Vec3): Vec3 {
  return add(origin, scale(dir, dot(sub(p, origin), dir)));
}

/** Point on the line (origin, dir) closest to a ray: used to drag a point along a locked axis. */
export function closestOnLineToRay(origin: Vec3, dir: Vec3, rayO: Vec3, rayD: Vec3): Vec3 {
  const w0 = sub(origin, rayO);
  const a = dot(dir, dir);
  const b = dot(dir, rayD);
  const c = dot(rayD, rayD);
  const d = dot(dir, w0);
  const e = dot(rayD, w0);
  const den = a * c - b * b;
  const t = Math.abs(den) < 1e-12 ? 0 : (b * e - c * d) / den;
  return add(origin, scale(dir, t));
}

// ------------------------------------------------------------------ polygons

/** Area vector (Newell): its length is the area of the planar polygon, its direction the normal. */
export function newell(points: Vec3[]): Vec3 {
  const n: Vec3 = [0, 0, 0];
  for (let i = 0; i < points.length; i++) {
    const a = points[i];
    const b = points[(i + 1) % points.length];
    n[0] += (a[1] - b[1]) * (a[2] + b[2]);
    n[1] += (a[2] - b[2]) * (a[0] + b[0]);
    n[2] += (a[0] - b[0]) * (a[1] + b[1]);
  }
  return scale(n, 0.5);
}

export function polylineLength(points: Vec3[], closed = false): number {
  let s = 0;
  for (let i = 1; i < points.length; i++) s += dist(points[i - 1], points[i]);
  if (closed && points.length > 2) s += dist(points[points.length - 1], points[0]);
  return s;
}

// ------------------------------------------------------------------ results

export type ResultKind = "length" | "area" | "angle" | "point";

export interface Part {
  label: string;
  kind: ResultKind | "coord";
  value: number;
}

export interface MeasureResult {
  kind: ResultKind;
  value: number; // SI, calibrated
  sigma: number; // 1 sigma, SI
  parts: Part[];
  warning?: string;
}

export interface MeasureContext {
  scale: number; // calibration factor (1 = LiDAR as captured)
  scaleSigma: number; // relative 1-sigma of that factor
  scanSigma: number; // m, 1-sigma accuracy of the scan itself
}

export function contextFor(cal: Calibration | null, scanSigma: number): MeasureContext {
  if (!cal) return { scale: 1, scaleSigma: UNCALIBRATED_SCALE_SIGMA, scanSigma };
  // The reference was measured on the scan (two picks) and with a tape: both limit the factor.
  const rel = Math.hypot(Math.SQRT2 * scanSigma, TAPE_SIGMA) / Math.max(cal.known, 0.05);
  return { scale: cal.scale, scaleSigma: rel, scanSigma };
}

function pointSigma(m: Measurement, i: number, ctx: MeasureContext): number {
  return Math.hypot(m.sigmas[i] ?? 0, ctx.scanSigma);
}

export function minPoints(type: Measurement["type"]): number {
  return { distance: 2, path: 2, area: 3, angle: 3, height: 2, planes: 2, point: 1 }[type];
}

export function compute(m: Measurement, ctx: MeasureContext): MeasureResult | null {
  const P = m.points;
  const k = ctx.scale;
  if (P.length < minPoints(m.type)) return null;
  const ps = P.map((_, i) => pointSigma(m, i, ctx));

  switch (m.type) {
    case "distance": {
      const d = sub(P[1], P[0]);
      const L = len(d) * k;
      const horiz = Math.hypot(d[0], d[2]) * k;
      return {
        kind: "length",
        value: L,
        sigma: Math.hypot(ps[0], ps[1], ctx.scaleSigma * L),
        parts: [
          { label: "Horizontal", kind: "length", value: horiz },
          { label: "Δx", kind: "length", value: Math.abs(d[0]) * k },
          { label: "Δy (vertical)", kind: "length", value: Math.abs(d[1]) * k },
          { label: "Δz", kind: "length", value: Math.abs(d[2]) * k },
          { label: "Slope", kind: "angle", value: Math.atan2(Math.abs(d[1]), Math.hypot(d[0], d[2])) * RAD },
        ],
      };
    }
    case "path": {
      const L = polylineLength(P) * k;
      const parts: Part[] = [];
      for (let i = 1; i < P.length; i++) parts.push({ label: `Segment ${i}`, kind: "length", value: dist(P[i - 1], P[i]) * k });
      return { kind: "length", value: L, sigma: Math.hypot(Math.hypot(...ps), ctx.scaleSigma * L), parts };
    }
    case "area": {
      const nv = newell(P);
      const A = len(nv) * k * k;
      const per = polylineLength(P, true) * k;
      const plane = fitPlane(P);
      const flat = Math.max(...P.map((p) => Math.abs(pointToPlane(p, plane)))) * k;
      const sMean = ps.reduce((s, v) => s + v, 0) / ps.length;
      const sigma = Math.hypot((per * sMean) / Math.sqrt(2 * P.length), 2 * ctx.scaleSigma * A);
      return {
        kind: "area",
        value: A,
        sigma,
        parts: [
          { label: "Perimeter", kind: "length", value: per },
          { label: "Corners", kind: "point", value: P.length },
          { label: "Out of plane", kind: "length", value: flat },
          { label: "Tilt from level", kind: "angle", value: angleBetween(norm(nv), [0, 1, 0]) > 90
              ? 180 - angleBetween(norm(nv), [0, 1, 0]) : angleBetween(norm(nv), [0, 1, 0]) },
        ],
        warning: flat > 0.03 ? "The corners aren't on one plane; the area is of their best-fit plane." : undefined,
      };
    }
    case "angle": {
      const u = sub(P[0], P[1]);
      const v = sub(P[2], P[1]);
      const lu = len(u);
      const lv = len(v);
      const sig = Math.sqrt((ps[0] / lu) ** 2 + (ps[2] / lv) ** 2 + ps[1] ** 2 * (1 / lu ** 2 + 1 / lv ** 2)) * RAD;
      return {
        kind: "angle",
        value: angleBetween(u, v),
        sigma: sig,
        parts: [
          { label: "Arm 1", kind: "length", value: lu * k },
          { label: "Arm 2", kind: "length", value: lv * k },
        ],
      };
    }
    case "height": {
      const h = (P[0][1] - P[1][1]) * k;
      return {
        kind: "length",
        value: Math.abs(h),
        sigma: Math.hypot(ps[0], ps[1], ctx.scaleSigma * Math.abs(h)),
        parts: [{ label: "Top elevation", kind: "length", value: P[0][1] * k }, { label: "Base elevation", kind: "length", value: P[1][1] * k }],
      };
    }
    case "planes": {
      const [A, B] = m.planes ?? [];
      if (!A || !B) return null;
      const ang = angleBetween(A.n, B.n);
      const tilt = Math.min(ang, 180 - ang);
      const dAB = Math.abs(pointToPlane(B.c, A));
      const dBA = Math.abs(pointToPlane(A.c, B));
      const D = ((dAB + dBA) / 2) * k;
      const fit = (p: Plane) => p.rms / Math.sqrt(Math.max(p.count, 1));
      const sigma = Math.hypot(fit(A), fit(B), Math.SQRT2 * ctx.scanSigma * 0.7, ctx.scaleSigma * D,
        tilt > 0.5 ? Math.abs(dAB - dBA) * k / 2 : 0);
      return {
        kind: "length",
        value: D,
        sigma,
        parts: [
          { label: "Angle between surfaces", kind: "angle", value: tilt },
          { label: "Surface 1 flatness (rms)", kind: "length", value: A.rms * k },
          { label: "Surface 2 flatness (rms)", kind: "length", value: B.rms * k },
          { label: "Centre to centre", kind: "length", value: dist(A.c, B.c) * k },
        ],
        warning: tilt > 3 ? `The surfaces are ${tilt.toFixed(1)}° from parallel; the distance is between their centres.` : undefined,
      };
    }
    case "point": {
      const p = P[0];
      return {
        kind: "point",
        value: 0,
        sigma: ps[0],
        // Coordinates stay in the scan's frame: calibration scales lengths, not positions.
        parts: [
          { label: "X", kind: "coord", value: p[0] },
          { label: "Y (elevation)", kind: "coord", value: p[1] },
          { label: "Z", kind: "coord", value: p[2] },
        ],
      };
    }
  }
}

/** Where the label of a measurement goes. */
export function labelAnchor(m: Measurement): Vec3 | null {
  const P = m.points;
  if (!P.length) return null;
  if (m.type === "distance" || m.type === "height" || m.type === "planes") return P.length > 1 ? lerp(P[0], P[1], 0.5) : P[0];
  if (m.type === "angle") return P[1] ?? P[0];
  if (m.type === "area") {
    const c = P.reduce<Vec3>((s, p) => add(s, p), [0, 0, 0]);
    return scale(c, 1 / P.length);
  }
  if (m.type === "path") return P[Math.floor((P.length - 1) / 2)] && P.length > 1
    ? lerp(P[Math.floor((P.length - 1) / 2)], P[Math.floor((P.length - 1) / 2) + 1] ?? P[0], 0.5) : P[0];
  return P[0];
}

export const TYPE_NAMES: Record<Measurement["type"], string> = {
  distance: "Distance",
  path: "Path",
  area: "Area",
  angle: "Angle",
  height: "Height",
  planes: "Wall to wall",
  point: "Point",
};

export function nextName(items: Measurement[], type: Measurement["type"]): string {
  const base = TYPE_NAMES[type];
  let n = items.filter((i) => i.type === type).length + 1;
  const names = new Set(items.map((i) => i.name));
  while (names.has(`${base} ${n}`)) n++;
  return `${base} ${n}`;
}
