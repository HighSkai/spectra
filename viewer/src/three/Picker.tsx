/**
 * Turns the mouse into measurement points: a live, snapped hover point while a tool is active,
 * and a pick on click (a press that doesn't move; drags still orbit and pan).
 *
 * Axis lock: with X / Y / Z (or Shift for the nearest axis) the next point is constrained to a
 * line through the previous point, so a click on the far wall gives the distance along that axis.
 */
import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { closestOnLine, closestOnLineToRay, dist, projectToPlane, sub } from "../lib/measure";
import { useApp } from "../state/app";
import { useMeasure } from "../state/measure";
import { useView } from "../state/view";
import type { PickPoint, Vec3 } from "../types";

const AXES: Record<"x" | "y" | "z", Vec3> = { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] };
const CLICK_PX = 5;

export function Picker() {
  const gl = useThree((s) => s.gl);
  const camera = useThree((s) => s.camera) as THREE.PerspectiveCamera;
  const mouse = useRef({ x: 0, y: 0, inside: false, shift: false });
  const down = useRef<{ x: number; y: number } | null>(null);
  const frame = useRef(0);
  const ray = useRef(new THREE.Raycaster());

  const pickAt = (clientX: number | null, clientY: number | null): PickPoint | null => {
    const v = useView.getState();
    const mm = v.measureMesh;
    if (!mm) return null;
    const r = gl.domElement.getBoundingClientRect();
    const ndc = clientX === null || clientY === null
      ? new THREE.Vector2(0, 0)
      : new THREE.Vector2(((clientX - r.left) / r.width) * 2 - 1, -((clientY - r.top) / r.height) * 2 + 1);
    ray.current.setFromCamera(ndc, camera);
    const R = ray.current.ray;
    mm.clip = v.section.enabled
      ? new THREE.Box3(new THREE.Vector3(...v.section.min).addScalar(-0.001), new THREE.Vector3(...v.section.max).addScalar(0.001))
      : null;
    const hit = mm.raycast(R, v.section);
    const ms = useMeasure.getState();
    const tool = ms.tool;
    let pp: PickPoint | null = null;
    let pxWorld = 0.002;
    if (hit) {
      const depth = new THREE.Vector3(...hit.point).sub(camera.position).dot(camera.getWorldDirection(new THREE.Vector3()));
      pxWorld = (2 * Math.max(depth, 0.05) * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2))) / Math.max(r.height, 1);
      if (tool === "planes") {
        const plane = mm.fitPatch(hit.point, hit.normal, Math.min(0.5, Math.max(0.08, 40 * pxWorld)));
        pp = plane
          ? { p: projectToPlane(hit.point, plane), n: plane.n, snap: "plane", sigma: plane.rms / Math.sqrt(plane.count), plane }
          : { p: hit.point, n: hit.normal, snap: "surface", sigma: 0.002 };
      } else {
        pp = mm.snap(hit, pxWorld, ms.snap);
      }
    }

    const prev = ms.draft?.points[ms.draft.points.length - 1]?.p;
    if (prev && tool !== "height" && tool !== "planes" && tool !== "point") {
      let lock = ms.axis !== "free" ? ms.axis : null;
      if (!lock && mouse.current.shift) {
        const d = sub(pp?.p ?? [R.origin.x + R.direction.x, R.origin.y + R.direction.y, R.origin.z + R.direction.z], prev);
        const a = [Math.abs(d[0]), Math.abs(d[1]), Math.abs(d[2])];
        lock = a[0] >= a[1] && a[0] >= a[2] ? "x" : a[1] >= a[2] ? "y" : "z";
      }
      if (lock) {
        const dir = AXES[lock];
        const p = pp ? closestOnLine(pp.p, prev, dir)
          : closestOnLineToRay(prev, dir, [R.origin.x, R.origin.y, R.origin.z], [R.direction.x, R.direction.y, R.direction.z]);
        pp = { p, n: pp?.n ?? [0, 1, 0], snap: "axis", sigma: pp?.sigma ?? 0.002, axis: lock };
      }
    }

    if (pp && tool === "height") {
      const b = mm.below(pp.p, v.section);
      if (b) {
        const floor = mm.fitPatch(b.point, b.normal, 0.15);
        pp.below = floor ? projectToPlane(b.point, floor) : b.point;
      }
    }
    return pp;
  };

  const project = (p: Vec3): [number, number] => {
    const r = gl.domElement.getBoundingClientRect();
    const v = new THREE.Vector3(...p).project(camera);
    return [((v.x + 1) / 2) * r.width, ((1 - v.y) / 2) * r.height];
  };

  const click = (clientX: number | null, clientY: number | null) => {
    const ms = useMeasure.getState();
    const tool = ms.tool;
    if (tool === "navigate") {
      ms.select(null);
      return;
    }
    const pp = pickAt(clientX, clientY);
    const app = useApp.getState();
    if (!pp) {
      app.toast("Nothing to measure there: click on the scan.", "info");
      return;
    }
    if (tool === "height") {
      if (!pp.below) {
        app.toast("There's no surface below that point.", "info");
        return;
      }
      ms.addPick({ ...pp, below: undefined });
      useMeasure.getState().addPick({ p: pp.below, n: [0, 1, 0], snap: "plane", sigma: 0.001 });
      return;
    }
    if (tool === "planes" && !pp.plane) {
      app.toast("Couldn't find a flat surface there. Click the middle of a wall, floor or tabletop.", "info");
      return;
    }
    if (tool === "planes" && ms.draft?.points.length === 1) {
      // Second surface: draw the dimension from the first pick, perpendicular onto the second plane.
      const first = ms.draft.points[0];
      const foot = projectToPlane(first.p, pp.plane!);
      ms.addPick({ ...pp, p: dist(foot, first.p) > 1e-6 ? foot : pp.p });
      return;
    }
    if (tool === "area" && ms.draft && ms.draft.points.length >= 3 && clientX !== null && clientY !== null) {
      const [fx, fy] = project(ms.draft.points[0].p);
      const r = gl.domElement.getBoundingClientRect();
      if (Math.hypot(fx - (clientX - r.left), fy - (clientY - r.top)) < 10) {
        ms.finishDraft();
        return;
      }
    }
    ms.addPick(pp);
  };

  useEffect(() => {
    const el = gl.domElement;
    const onMove = (e: PointerEvent) => {
      mouse.current = { x: e.clientX, y: e.clientY, inside: true, shift: e.shiftKey };
    };
    const onLeave = () => {
      mouse.current.inside = false;
      useView.setState({ hover: null });
    };
    const onDown = (e: PointerEvent) => {
      if (e.button === 0) down.current = { x: e.clientX, y: e.clientY };
    };
    const onUp = (e: PointerEvent) => {
      const d = down.current;
      down.current = null;
      if (e.button !== 0 || !d || Math.hypot(e.clientX - d.x, e.clientY - d.y) > CLICK_PX) return;
      const v = useView.getState();
      if (v.nav === "walk") {
        if (v.pointerLocked) click(null, null);
        return;
      }
      click(e.clientX, e.clientY);
    };
    const onDbl = () => {
      const ms = useMeasure.getState();
      if (ms.draft && (ms.draft.type === "path" || ms.draft.type === "area")) ms.finishDraft();
    };
    const onKey = (e: KeyboardEvent) => {
      mouse.current.shift = e.shiftKey;
    };
    const noMenu = (e: Event) => e.preventDefault();
    el.addEventListener("pointermove", onMove);
    el.addEventListener("pointerleave", onLeave);
    el.addEventListener("pointerdown", onDown);
    el.addEventListener("pointerup", onUp);
    el.addEventListener("dblclick", onDbl);
    el.addEventListener("contextmenu", noMenu);
    window.addEventListener("keydown", onKey);
    window.addEventListener("keyup", onKey);
    return () => {
      el.removeEventListener("pointermove", onMove);
      el.removeEventListener("pointerleave", onLeave);
      el.removeEventListener("pointerdown", onDown);
      el.removeEventListener("pointerup", onUp);
      el.removeEventListener("dblclick", onDbl);
      el.removeEventListener("contextmenu", noMenu);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("keyup", onKey);
    };
  }, [gl, camera]); // eslint-disable-line react-hooks/exhaustive-deps

  useFrame(() => {
    if (frame.current++ % 2) return;
    const tool = useMeasure.getState().tool;
    const v = useView.getState();
    if (tool === "navigate") {
      if (v.hover) useView.setState({ hover: null });
      return;
    }
    const locked = v.nav === "walk" && v.pointerLocked;
    if (!locked && (!mouse.current.inside || down.current)) return;
    const pp = locked ? pickAt(null, null) : pickAt(mouse.current.x, mouse.current.y);
    const h = v.hover;
    if (!pp && !h) return;
    if (pp && h && dist(pp.p, h.p) < 1e-5 && pp.snap === h.snap && pp.axis === h.axis) return;
    useView.setState({ hover: pp });
  });

  return null;
}
