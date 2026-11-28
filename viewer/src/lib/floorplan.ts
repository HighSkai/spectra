/**
 * Floor plan for the minimap: slice the collision mesh with a horizontal plane at
 * wall height and keep the resulting line segments, as [x1, z1, x2, z2, ...].
 */
export function sliceAtHeight(
  positions: ArrayLike<number>,
  index: ArrayLike<number> | null,
  height: number,
): Float32Array {
  const h = height + 1e-4; // avoid vertices exactly on the plane
  const out: number[] = [];
  const triCount = index ? index.length / 3 : positions.length / 9;
  const pt: number[] = [];
  for (let t = 0; t < triCount; t++) {
    pt.length = 0;
    for (let e = 0; e < 3; e++) {
      const ia = index ? index[t * 3 + e] : t * 3 + e;
      const ib = index ? index[t * 3 + ((e + 1) % 3)] : t * 3 + ((e + 1) % 3);
      const ya = positions[ia * 3 + 1] - h;
      const yb = positions[ib * 3 + 1] - h;
      if ((ya < 0) === (yb < 0)) continue;
      const s = ya / (ya - yb);
      pt.push(
        positions[ia * 3] + (positions[ib * 3] - positions[ia * 3]) * s,
        positions[ia * 3 + 2] + (positions[ib * 3 + 2] - positions[ia * 3 + 2]) * s,
      );
    }
    if (pt.length === 4) out.push(pt[0], pt[1], pt[2], pt[3]);
  }
  return new Float32Array(out);
}

export interface PlanBounds {
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
}

export function segmentBounds(seg: Float32Array): PlanBounds | null {
  if (seg.length < 4) return null;
  let minX = Infinity, maxX = -Infinity, minZ = Infinity, maxZ = -Infinity;
  for (let i = 0; i < seg.length; i += 2) {
    minX = Math.min(minX, seg[i]);
    maxX = Math.max(maxX, seg[i]);
    minZ = Math.min(minZ, seg[i + 1]);
    maxZ = Math.max(maxZ, seg[i + 1]);
  }
  return { minX, maxX, minZ, maxZ };
}
