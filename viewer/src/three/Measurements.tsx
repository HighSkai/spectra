/** Measurements drawn in the scene: dimension lines, points, area fills, angle arcs, labels, the snap cursor. */
import { Html, Line } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";
import { add, compute, contextFor, cross, dist, dot, labelAnchor, len, lerp, norm, scale, sub } from "../lib/measure";
import { formatAngle, formatArea, formatLength, formatSmall } from "../lib/units";
import { useApp } from "../state/app";
import { useMeasure } from "../state/measure";
import { useView } from "../state/view";
import type { Measurement, PickPoint, Plane, Units, Vec3 } from "../types";

export const COLORS = {
  dim: "#31a8ff",
  selected: "#ffffff",
  draft: "#ffd43b",
  x: "#ff5f5f",
  y: "#61d26f",
  z: "#5b9bff",
  snapEdge: "#ff4fd8",
  snapPlane: "#2fe0ff",
  snapSurface: "#e0e0e0",
};

const ON_TOP = { depthTest: false, transparent: true };

export function formatResult(m: Measurement, units: Units, decimals: number | null, ctx: ReturnType<typeof contextFor>,
  withSigma: boolean): string {
  const r = compute(m, ctx);
  if (!r) return "-";
  const pm = withSigma ? `  ±${r.kind === "angle" ? formatAngle(2 * r.sigma) : r.kind === "area" ? formatArea(2 * r.sigma, units) : formatSmall(2 * r.sigma, units)}` : "";
  if (r.kind === "length") return formatLength(r.value, units, decimals) + pm;
  if (r.kind === "area") return formatArea(r.value, units, decimals) + pm;
  if (r.kind === "angle") return formatAngle(r.value) + pm;
  const [x, y, z] = r.parts.map((p) => formatLength(p.value, units, decimals));
  return `${x}, ${y}, ${z}`;
}

function Dots({ points, color, size = 7 }: { points: Vec3[]; color: string; size?: number }) {
  const geom = useMemo(() => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(points.flat(), 3));
    return g;
  }, [points]);
  return (
    <points geometry={geom} renderOrder={31}>
      <pointsMaterial color={color} size={size} sizeAttenuation={false} {...ON_TOP} />
    </points>
  );
}

function Fill({ points, color, opacity = 0.16 }: { points: Vec3[]; color: string; opacity?: number }) {
  const geom = useMemo(() => {
    if (points.length < 3) return null;
    // Triangulate in the polygon's own plane.
    const c = scale(points.reduce<Vec3>((s, p) => add(s, p), [0, 0, 0]), 1 / points.length);
    let n: Vec3 = [0, 0, 0];
    for (let i = 0; i < points.length; i++) n = add(n, cross(sub(points[i], c), sub(points[(i + 1) % points.length], c)));
    n = norm(n);
    const u = norm(Math.abs(n[1]) < 0.9 ? cross([0, 1, 0], n) : cross([1, 0, 0], n));
    const v = cross(n, u);
    const flat = points.map((p) => new THREE.Vector2(dot(sub(p, c), u), dot(sub(p, c), v)));
    const tris = THREE.ShapeUtils.triangulateShape(flat, []);
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(points.flat(), 3));
    g.setIndex(tris.flat());
    return g;
  }, [points]);
  if (!geom) return null;
  return (
    <mesh geometry={geom} renderOrder={29}>
      <meshBasicMaterial color={color} opacity={opacity} side={THREE.DoubleSide} depthWrite={false} {...ON_TOP} />
    </mesh>
  );
}

function arcPoints(a: Vec3, b: Vec3, c: Vec3): Vec3[] {
  const u = norm(sub(a, b));
  const w = norm(sub(c, b));
  const r = Math.min(0.35, 0.3 * Math.min(dist(a, b), dist(c, b)));
  const ang = Math.acos(Math.max(-1, Math.min(1, dot(u, w))));
  const perp = norm(sub(w, scale(u, dot(u, w))));
  const out: Vec3[] = [];
  for (let i = 0; i <= 24; i++) {
    const t = (ang * i) / 24;
    out.push(add(b, add(scale(u, r * Math.cos(t)), scale(perp, r * Math.sin(t)))));
  }
  return out;
}

function planeDisc(pl: Plane): Vec3[] {
  const n = pl.n;
  const u = norm(Math.abs(n[1]) < 0.9 ? cross([0, 1, 0], n) : cross([1, 0, 0], n));
  const v = cross(n, u);
  const r = Math.min(pl.radius, 0.35);
  const out: Vec3[] = [];
  for (let i = 0; i < 40; i++) {
    const t = (i / 40) * Math.PI * 2;
    out.push(add(pl.c, add(scale(u, r * Math.cos(t)), scale(v, r * Math.sin(t)))));
  }
  return out;
}

/** End ticks across a dimension line, so it reads as a dimension, not a stray line. */
function ticks(a: Vec3, b: Vec3, size = 0.04): Vec3[][] {
  const d = norm(sub(b, a));
  let side = cross(d, [0, 1, 0]);
  if (len(side) < 0.2) side = cross(d, [1, 0, 0]);
  side = scale(norm(side), size);
  return [a, b].map((p) => [sub(p, side), add(p, side)]);
}

function Shape({ m, color, width }: { m: Measurement; color: string; width: number }) {
  const P = m.points;
  const line = (pts: Vec3[], w = width, c = color, dashed = false) => (
    <Line points={pts} color={c} lineWidth={w} dashed={dashed} dashSize={0.05} gapSize={0.035} renderOrder={30} {...ON_TOP} />
  );
  if (P.length < 2 && m.type !== "planes") return <Dots points={P} color={color} size={m.type === "point" ? 9 : 7} />;
  switch (m.type) {
    case "distance":
    case "height":
      return (
        <group>
          {line(P)}
          {ticks(P[0], P[1]).map((t, i) => <group key={i}>{line(t, width)}</group>)}
          <Dots points={P} color={color} />
        </group>
      );
    case "path":
      return (
        <group>
          {line(P)}
          <Dots points={P} color={color} />
        </group>
      );
    case "area":
      return (
        <group>
          {P.length >= 3 && <Fill points={P} color={color} />}
          {line(P.length >= 3 ? [...P, P[0]] : P)}
          <Dots points={P} color={color} />
        </group>
      );
    case "angle":
      return (
        <group>
          {line(P)}
          {P.length === 3 && line(arcPoints(P[0], P[1], P[2]), width * 0.8)}
          <Dots points={P} color={color} />
        </group>
      );
    case "planes":
      return (
        <group>
          {(m.planes ?? []).map((pl, i) => (
            <group key={i}>
              <Fill points={planeDisc(pl)} color={color} opacity={0.12} />
              {line([...planeDisc(pl), planeDisc(pl)[0]], 1, color, true)}
            </group>
          ))}
          {P.length === 2 && line(P)}
          {P.length === 2 && ticks(P[0], P[1]).map((t, i) => <group key={i}>{line(t, width)}</group>)}
          <Dots points={P} color={color} />
        </group>
      );
    case "point":
      return <Dots points={P} color={color} size={9} />;
  }
}

/**
 * All measurement labels in one screen-space layer. Each frame they are projected and, where two
 * would overlap, the later one steps up or down until it is clear, so dense areas stay readable.
 */
function Labels({ items, texts, selected }: { items: Measurement[]; texts: Record<string, string>; selected: string | null }) {
  const camera = useThree((s) => s.camera);
  const size = useThree((s) => s.size);
  const refs = useRef(new Map<string, HTMLButtonElement>());
  const anchors = useMemo(() => items.map((m) => ({ id: m.id, at: labelAnchor(m) })), [items]);
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(() => {
    const placed: { x: number; y: number; w: number; h: number }[] = [];
    const order = [...anchors].sort((a, b) => (a.id === selected ? -1 : b.id === selected ? 1 : 0));
    for (const { id, at } of order) {
      const el = refs.current.get(id);
      if (!el || !at) continue;
      v.set(at[0], at[1], at[2]).project(camera);
      if (v.z > 1 || Math.abs(v.x) > 1.2 || Math.abs(v.y) > 1.2) {
        el.style.visibility = "hidden";
        continue;
      }
      const w = el.offsetWidth;
      const h = el.offsetHeight;
      const x = ((v.x + 1) / 2) * size.width - w / 2;
      const y0 = ((1 - v.y) / 2) * size.height - h - 10;
      let y = y0;
      for (const step of [0, -1, 1, -2, 2, -3, 3, -4, 4]) {
        y = y0 + step * (h + 3);
        if (!placed.some((r) => x < r.x + r.w + 3 && x + w + 3 > r.x && y < r.y + r.h && y + h > r.y)) break;
      }
      placed.push({ x, y, w, h });
      el.style.visibility = "visible";
      el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
    }
  });
  return (
    // Pinned to the canvas: drei otherwise moves a fullscreen layer with the projected world origin.
    <Html fullscreen calculatePosition={(_o, _c, s) => [s.width / 2, s.height / 2]} zIndexRange={[40, 10]}
          style={{ pointerEvents: "none" }}>
      <div className="label-layer">
        {items.map((m) => (
          <button key={m.id} ref={(el) => {
                    if (el) refs.current.set(m.id, el);
                    else refs.current.delete(m.id);
                  }}
                  className={`dim-label${m.id === selected ? " selected" : ""}`} style={{ visibility: "hidden" }}
                  onPointerDown={(e) => e.stopPropagation()}
                  onClick={(e) => {
                    e.stopPropagation();
                    useMeasure.getState().select(m.id);
                  }}>
            <span className="dim-name">{m.name}</span>
            <span className="dim-value">{texts[m.id]}</span>
          </button>
        ))}
      </div>
    </Html>
  );
}

function snapColor(p: PickPoint): string {
  if (p.axis) return COLORS[p.axis];
  if (p.snap === "corner" || p.snap === "edge" || p.snap === "vertex") return COLORS.snapEdge;
  if (p.snap === "plane") return COLORS.snapPlane;
  return COLORS.snapSurface;
}

const SNAP_NAMES: Record<string, string> = {
  corner: "Corner", edge: "Edge", vertex: "Vertex", plane: "Surface (fitted)", surface: "Surface", axis: "Axis",
};

function Cursor({ p }: { p: PickPoint }) {
  const color = snapColor(p);
  const ring = useMemo(() => {
    const n = p.n;
    const u = norm(Math.abs(n[1]) < 0.9 ? cross([0, 1, 0], n) : cross([1, 0, 0], n));
    const v = cross(n, u);
    const pts: Vec3[] = [];
    for (let i = 0; i <= 32; i++) {
      const t = (i / 32) * Math.PI * 2;
      pts.push(add(p.p, add(scale(u, 0.03 * Math.cos(t)), scale(v, 0.03 * Math.sin(t)))));
    }
    return pts;
  }, [p]);
  return (
    <group>
      <Line points={ring} color={color} lineWidth={1.5} renderOrder={40} {...ON_TOP} />
      <Dots points={[p.p]} color={color} size={6} />
      {p.plane && useMeasure.getState().tool === "planes" && (
        <Line points={[...planeDisc(p.plane), planeDisc(p.plane)[0]]} color={COLORS.snapPlane} lineWidth={1} dashed
              dashSize={0.04} gapSize={0.03} renderOrder={40} {...ON_TOP} />
      )}
      {p.below && <Line points={[p.p, p.below]} color={COLORS.draft} lineWidth={1.5} dashed dashSize={0.05} gapSize={0.04} renderOrder={40} {...ON_TOP} />}
      <Html position={p.p} zIndexRange={[50, 40]} style={{ pointerEvents: "none" }}>
        <div className={`snap-tag snap-${p.axis ? "axis" : p.snap}`}>{p.axis ? `${p.axis.toUpperCase()} axis` : SNAP_NAMES[p.snap]}</div>
      </Html>
    </group>
  );
}

function DraftView() {
  const draft = useMeasure((s) => s.draft);
  const hover = useView((s) => s.hover);
  const prefs = useApp((s) => s.prefs);
  const cal = useMeasure((s) => s.doc.calibration);
  if (!draft) return null;
  const pts = draft.points.map((p) => p.p);
  const live: Vec3[] = hover && draft.type !== "height" ? [...pts, hover.p] : pts;
  const preview: Measurement = {
    id: "draft", type: draft.type, name: "", points: live, snaps: [], sigmas: [], visible: true, created: 0,
    planes: draft.type === "planes" ? [...draft.points.map((p) => p.plane!), ...(hover?.plane ? [hover.plane] : [])].filter(Boolean) : undefined,
  };
  if (draft.type === "planes" && hover?.plane && pts.length === 1) {
    preview.points = [pts[0], add(pts[0], scale(hover.plane.n, -dot(sub(pts[0], hover.plane.c), hover.plane.n)))];
  }
  const ctx = contextFor(cal, prefs.scanSigmaMm / 1000);
  const last = pts[pts.length - 1];
  const axisColor = hover?.axis ? COLORS[hover.axis] : COLORS.draft;
  return (
    <group>
      <Shape m={{ ...preview, points: pts }} color={COLORS.draft} width={2} />
      {hover && last && draft.type !== "height" && draft.type !== "planes" && (
        <Line points={[last, hover.p]} color={axisColor} lineWidth={2} dashed dashSize={0.06} gapSize={0.04} renderOrder={35} {...ON_TOP} />
      )}
      {draft.type === "area" && hover && pts.length >= 2 && (
        <Line points={[hover.p, pts[0]]} color={COLORS.draft} lineWidth={1} dashed dashSize={0.04} gapSize={0.04} renderOrder={35} {...ON_TOP} />
      )}
      {draft.type === "planes" && preview.points.length === 2 && (
        <Line points={preview.points} color={COLORS.draft} lineWidth={2} renderOrder={35} {...ON_TOP} />
      )}
      {preview.points.length >= 2 && (
        <Html position={lerp(preview.points[preview.points.length - 2], preview.points[preview.points.length - 1], 0.5)} center
              zIndexRange={[45, 30]} style={{ pointerEvents: "none" }}>
          <div className="dim-label live"><span className="dim-value">{formatResult(preview, prefs.units, prefs.decimals, ctx, false)}</span></div>
        </Html>
      )}
    </group>
  );
}

export function MeasurementsLayer() {
  const items = useMeasure((s) => s.doc.items);
  const selected = useMeasure((s) => s.selected);
  const cal = useMeasure((s) => s.doc.calibration);
  const show = useView((s) => s.layers.measurements);
  const labels = useView((s) => s.layers.labels);
  const hover = useView((s) => s.hover);
  const prefs = useApp((s) => s.prefs);
  const ctx = contextFor(cal, prefs.scanSigmaMm / 1000);
  const visible = useMemo(() => items.filter((m) => m.visible), [items]);
  const texts = Object.fromEntries(visible.map((m) => [m.id, formatResult(m, prefs.units, prefs.decimals, ctx, false)]));
  return (
    <group>
      {show && visible.map((m) => (
        <Shape key={m.id} m={m} color={m.id === selected ? COLORS.selected : COLORS.dim} width={m.id === selected ? 3 : 2} />
      ))}
      {show && labels && visible.length > 0 && <Labels items={visible} texts={texts} selected={selected} />}
      <DraftView />
      {hover && <Cursor p={hover} />}
    </group>
  );
}
