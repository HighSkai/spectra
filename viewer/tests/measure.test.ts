import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { describe, expect, it } from "vitest";
import { toCsv } from "../src/lib/export";
import { compute, contextFor, eigenSym3, fitPlane, intersectPlanes, newell, nextName } from "../src/lib/measure";
import { formatArea, formatLength, inchFraction, parseLength } from "../src/lib/units";
import { MeasureMesh } from "../src/three/MeasureMesh";
import type { MeasureDoc, Measurement, Vec3 } from "../src/types";

const m = (type: Measurement["type"], points: Vec3[], extra: Partial<Measurement> = {}): Measurement => ({
  id: "t", type, name: "t", points, snaps: points.map(() => "surface"), sigmas: points.map(() => 0), visible: true, created: 0, ...extra,
});
const exact = { scale: 1, scaleSigma: 0, scanSigma: 0 };

describe("units", () => {
  it("formats metric and imperial", () => {
    expect(formatLength(2.4157, "m")).toBe("2.416 m");
    expect(formatLength(2.4157, "mm")).toBe("2416 mm");
    expect(formatLength(2.4157, "cm")).toBe("241.6 cm");
    expect(formatLength(0.0254 * 95.5, "ft-in")).toBe("7′ 11 1/2″");
    expect(formatLength(0.3048 * 3, "ft-in")).toBe("3′ 0″");
    expect(inchFraction(3.999)).toBe("4");
    expect(formatArea(12.3456, "m")).toBe("12.35 m²");
  });

  it("parses typed lengths", () => {
    expect(parseLength("2.41 m", "mm")).toBeCloseTo(2.41);
    expect(parseLength("241cm", "m")).toBeCloseTo(2.41);
    expect(parseLength("2410", "mm")).toBeCloseTo(2.41);
    expect(parseLength(`7' 11 1/2"`, "m")).toBeCloseTo(0.0254 * 95.5, 6);
    expect(parseLength("7 ft 11.5 in", "m")).toBeCloseTo(0.0254 * 95.5, 6);
    expect(parseLength("95.5\"", "m")).toBeCloseTo(0.0254 * 95.5, 6);
    expect(parseLength("6.5", "ft-in")).toBeCloseTo(6.5 * 0.3048, 6);
    expect(parseLength("2,41 m", "m")).toBeCloseTo(2.41);
    expect(parseLength("abc", "m")).toBeNull();
  });
});

describe("geometry", () => {
  it("eigen-decomposes symmetric matrices", () => {
    const { values } = eigenSym3([[2, 1, 0], [1, 2, 0], [0, 0, 5]]);
    expect(values[0]).toBeCloseTo(1);
    expect(values[1]).toBeCloseTo(3);
    expect(values[2]).toBeCloseTo(5);
  });

  it("fits a plane and reports its roughness", () => {
    const pts: Vec3[] = [];
    for (let i = 0; i < 20; i++) for (let j = 0; j < 20; j++) pts.push([i * 0.1, 2 + ((i + j) % 2 ? 0.003 : -0.003), j * 0.1]);
    const p = fitPlane(pts);
    expect(Math.abs(p.n[1])).toBeCloseTo(1, 6);
    expect(p.c[1]).toBeCloseTo(2, 6);
    expect(p.rms).toBeCloseTo(0.003, 4);
  });

  it("intersects two walls into their corner line", () => {
    const line = intersectPlanes({ n: [1, 0, 0], c: [2, 0, 0] }, { n: [0, 0, 1], c: [0, 0, -3] }, [1.9, 1.2, -2.9]);
    expect(line).not.toBeNull();
    expect(line!.p[0]).toBeCloseTo(2);
    expect(line!.p[1]).toBeCloseTo(1.2);
    expect(line!.p[2]).toBeCloseTo(-3);
    expect(Math.abs(line!.d[1])).toBeCloseTo(1);
  });

  it("computes polygon areas in any orientation", () => {
    const sq: Vec3[] = [[0, 0, 0], [2, 0, 0], [2, 0, 3], [0, 0, 3]];
    expect(Math.hypot(...newell(sq))).toBeCloseTo(6);
    const tilted: Vec3[] = sq.map(([x, , z]) => [x, z * 0.5, z * Math.sqrt(0.75)]);
    expect(Math.hypot(...newell(tilted))).toBeCloseTo(6);
  });
});

describe("measurements", () => {
  it("distance with components", () => {
    const r = compute(m("distance", [[0, 0, 0], [3, 4, 0]]), exact)!;
    expect(r.value).toBeCloseTo(5);
    expect(r.parts.find((p) => p.label === "Horizontal")!.value).toBeCloseTo(3);
    expect(r.parts.find((p) => p.label.startsWith("Δy"))!.value).toBeCloseTo(4);
  });

  it("calibration scales lengths and areas", () => {
    const ctx = contextFor({ scale: 1.01, referenceId: "r", referenceName: "door", known: 2.02, measured: 2, date: "" }, 0.004);
    expect(compute(m("distance", [[0, 0, 0], [2, 0, 0]]), ctx)!.value).toBeCloseTo(2.02);
    const area = compute(m("area", [[0, 0, 0], [1, 0, 0], [1, 0, 1], [0, 0, 1]]), ctx)!;
    expect(area.value).toBeCloseTo(1.0201);
    expect(compute(m("angle", [[1, 0, 0], [0, 0, 0], [0, 0, 1]]), ctx)!.value).toBeCloseTo(90);
  });

  it("calibration shrinks the uncertainty of long measurements", () => {
    const d = m("distance", [[0, 0, 0], [5, 0, 0]]);
    const before = compute(d, contextFor(null, 0.004))!.sigma;
    const after = compute(d, contextFor({ scale: 1, referenceId: "r", referenceName: "tape", known: 3, measured: 3, date: "" }, 0.004))!.sigma;
    expect(before).toBeGreaterThan(0.024); // 0.5 % of 5 m dominates
    expect(after).toBeLessThan(0.02);
  });

  it("wall to wall uses the fitted planes", () => {
    const planes = [
      { n: [1, 0, 0] as Vec3, c: [0, 1.2, 0.5] as Vec3, rms: 0.002, count: 40, radius: 0.2 },
      { n: [-1, 0, 0] as Vec3, c: [3.5, 1.0, -0.4] as Vec3, rms: 0.002, count: 40, radius: 0.2 },
    ];
    const r = compute(m("planes", [[0, 1.2, 0.5], [3.5, 1.2, 0.5]], { planes }), exact)!;
    expect(r.value).toBeCloseTo(3.5, 6);
    expect(r.warning).toBeUndefined();
  });

  it("height and angle", () => {
    expect(compute(m("height", [[1, 2.7, 1], [1, 0, 1]]), exact)!.value).toBeCloseTo(2.7);
    expect(compute(m("angle", [[1, 0, 0], [0, 0, 0], [1, 1, 0]]), exact)!.value).toBeCloseTo(45);
  });

  it("names measurements in sequence", () => {
    expect(nextName([m("distance", []), { ...m("distance", []), name: "Distance 2" }], "distance")).toBe("Distance 3");
  });

  it("exports CSV in display units", () => {
    const doc: MeasureDoc = { version: 1, calibration: null, items: [{ ...m("distance", [[0, 0, 0], [2.5, 0, 0]]), name: "Wall, north" }] };
    const csv = toCsv(doc, "cm", 0.004, "Room");
    expect(csv).toContain('"Wall, north",Distance,250,cm');
  });
});

/** A 4 x 2.6 x 3 m room scanned like a LiDAR mesh: many small triangles, ±2 mm noise. */
function noisyRoom(): THREE.BufferGeometry {
  const parts: THREE.BufferGeometry[] = [];
  const add = (w: number, h: number, mtx: THREE.Matrix4) => parts.push(new THREE.PlaneGeometry(w, h, Math.round(w * 12), Math.round(h * 12)).applyMatrix4(mtx));
  add(4, 3, new THREE.Matrix4().makeRotationX(-Math.PI / 2).setPosition(2, 0, 1.5)); // floor y=0, x 0..4, z 0..3
  add(4, 3, new THREE.Matrix4().makeRotationX(Math.PI / 2).setPosition(2, 2.6, 1.5)); // ceiling
  add(3, 2.6, new THREE.Matrix4().makeRotationY(Math.PI / 2).setPosition(0, 1.3, 1.5)); // wall x=0
  add(3, 2.6, new THREE.Matrix4().makeRotationY(-Math.PI / 2).setPosition(4, 1.3, 1.5)); // wall x=4
  add(4, 2.6, new THREE.Matrix4().setPosition(2, 1.3, 0)); // wall z=0
  add(4, 2.6, new THREE.Matrix4().makeRotationY(Math.PI).setPosition(2, 1.3, 3)); // wall z=3
  const g = mergeGeometries(parts.map((p) => p.toNonIndexed()))!;
  let seed = 7;
  const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) * 2 - 1;
  const pos = g.attributes.position;
  for (let i = 0; i < pos.count; i += 3) {
    // shift each triangle along its own normal: rough, like a real scan
    const a = new THREE.Vector3().fromBufferAttribute(pos, i);
    const b = new THREE.Vector3().fromBufferAttribute(pos, i + 1);
    const c = new THREE.Vector3().fromBufferAttribute(pos, i + 2);
    const n = new THREE.Triangle(a, b, c).getNormal(new THREE.Vector3()).multiplyScalar(rand() * 0.002);
    for (let k = 0; k < 3; k++) pos.setXYZ(i + k, pos.getX(i + k) + n.x, pos.getY(i + k) + n.y, pos.getZ(i + k) + n.z);
  }
  return g;
}

describe("snapping on a noisy scan", () => {
  const mm = new MeasureMesh(noisyRoom());
  const ray = (o: Vec3, d: Vec3) => new THREE.Ray(new THREE.Vector3(...o), new THREE.Vector3(...d).normalize());

  it("fitted-surface snap removes the noise", () => {
    const hit = mm.raycast(ray([2, 1.3, 1.5], [1, 0.05, 0.02]))!;
    expect(hit).not.toBeNull();
    const pp = mm.snap(hit, 0.002, { vertex: false, edge: false, plane: true });
    expect(pp.snap).toBe("plane");
    expect(Math.abs(pp.p[0] - 4)).toBeLessThan(0.0015);
  });

  it("wall-to-wall distance is accurate to about a millimetre", () => {
    const a = mm.raycast(ray([2, 1.2, 1.4], [-1, 0, 0]))!;
    const b = mm.raycast(ray([2, 1.2, 1.4], [1, 0, 0]))!;
    const pa = mm.fitPatch(a.point, a.normal, 0.3)!;
    const pb = mm.fitPatch(b.point, b.normal, 0.3)!;
    const r = compute(m("planes", [pa.c, pb.c], { planes: [pa, pb] }), exact)!;
    expect(Math.abs(r.value - 4)).toBeLessThan(0.001);
  });

  it("finds a room corner where three surfaces meet", () => {
    const hit = mm.raycast(ray([2, 1.3, 1.5], [1.98, 1.27, -1.48]))!; // aim near the (4, 2.6, 0) corner
    const pp = mm.snap(hit, 0.003, { vertex: false, edge: true, plane: true });
    expect(pp.snap).toBe("corner");
    expect(Math.hypot(pp.p[0] - 4, pp.p[1] - 2.6, pp.p[2])).toBeLessThan(0.004);
  });

  it("snaps onto the edge between wall and floor", () => {
    const hit = mm.raycast(ray([2, 1.3, 1.5], [1.97, -1.29, 0.2]))!; // near the x=4 / floor edge, mid-wall
    const pp = mm.snap(hit, 0.003, { vertex: false, edge: true, plane: true });
    expect(pp.snap).toBe("edge");
    expect(Math.abs(pp.p[0] - 4)).toBeLessThan(0.003);
    expect(Math.abs(pp.p[1])).toBeLessThan(0.003);
  });

  it("finds the floor below a point", () => {
    const hit = mm.below([1, 0.9, 1]);
    expect(hit).not.toBeNull();
    expect(Math.abs(hit!.point[1])).toBeLessThan(0.003);
  });

  it("respects the section box", () => {
    const section = { enabled: true, min: [-1, -1, -1] as Vec3, max: [5, 2.0, 4] as Vec3 };
    const up = ray([2, 1, 1.5], [0, 1, 0]);
    expect(mm.raycast(up)).not.toBeNull();
    expect(mm.raycast(up, section)).toBeNull(); // the ceiling is cut away
  });
});
