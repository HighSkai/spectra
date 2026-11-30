/**
 * Orbit navigation, CAD style: left-drag orbits (around the point under the cursor), right- or
 * middle-drag pans, the wheel zooms toward the cursor. View requests (top, front, iso, frame)
 * glide the camera.
 */
import { CameraControls, CameraControlsImpl } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { useApp } from "../state/app";
import { useView, type ViewRequest } from "../state/view";

const _t = new THREE.Vector3();
const _p = new THREE.Vector3();
const _dir = new THREE.Vector3();

function sceneBox(): THREE.Box3 {
  const b = useView.getState().manifest?.bounds;
  return b ? new THREE.Box3(new THREE.Vector3(...b.min), new THREE.Vector3(...b.max)) : new THREE.Box3(new THREE.Vector3(-3, 0, -3), new THREE.Vector3(3, 3, 3));
}

const DIRS: Record<string, [number, number, number]> = {
  top: [0, 1, 0.0001],
  front: [0, 0, 1],
  back: [0, 0, -1],
  left: [-1, 0, 0],
  right: [1, 0, 0],
  iso: [1, 0.85, 1.15],
};

export function applyView(c: CameraControlsImpl, req: Pick<ViewRequest, "view" | "target" | "radius">, smooth = true) {
  const box = sceneBox();
  const center = req.target ? new THREE.Vector3(...req.target) : box.getCenter(new THREE.Vector3());
  const size = req.radius ? req.radius * 2 : box.getSize(new THREE.Vector3()).length();
  if (req.view === "frame") {
    if (req.target) {
      c.getPosition(_p);
      c.getTarget(_t);
      _dir.subVectors(_p, _t).normalize();
      const d = Math.max(0.6, size * 1.2);
      void c.setLookAt(center.x + _dir.x * d, center.y + _dir.y * d, center.z + _dir.z * d, center.x, center.y, center.z, smooth);
    } else void c.fitToBox(box, smooth, { paddingTop: 0.4, paddingBottom: 0.4, paddingLeft: 0.4, paddingRight: 0.4 });
    return;
  }
  const d = new THREE.Vector3(...DIRS[req.view]).normalize();
  const cam = c.camera as THREE.PerspectiveCamera;
  const fov = THREE.MathUtils.degToRad(cam.fov ?? 50);
  const dist = (size * 0.55) / Math.tan(fov / 2);
  void c.setLookAt(center.x + d.x * dist, center.y + d.y * dist, center.z + d.z * dist, center.x, center.y, center.z, smooth);
}

export function OrbitNav() {
  const ref = useRef<CameraControls>(null);
  const gl = useThree((s) => s.gl);
  const camera = useThree((s) => s.camera);
  const request = useView((s) => s.viewRequest);
  const invert = useApp((s) => s.prefs.invertWheel);
  const frame = useRef(0);

  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    c.mouseButtons.left = CameraControlsImpl.ACTION.ROTATE;
    c.mouseButtons.middle = CameraControlsImpl.ACTION.TRUCK;
    c.mouseButtons.right = CameraControlsImpl.ACTION.TRUCK;
    c.mouseButtons.wheel = CameraControlsImpl.ACTION.DOLLY;
    c.dollySpeed = invert ? -1 : 1;
  }, [invert]);

  // First open: a three-quarter view of the whole scan.
  useEffect(() => {
    const c = ref.current;
    if (c) applyView(c, { view: "iso" }, false);
  }, []);

  useEffect(() => {
    const c = ref.current;
    if (c && request) applyView(c, request);
  }, [request]);

  // Orbit around what's under the cursor, like CAD tools do.
  useEffect(() => {
    const el = gl.domElement;
    const ray = new THREE.Raycaster();
    const ndc = new THREE.Vector2();
    const onDown = (e: PointerEvent) => {
      const c = ref.current;
      const mm = useView.getState().measureMesh;
      if (!c || !mm || e.button !== 0 || !useApp.getState().prefs.orbitAtCursor) return;
      const r = el.getBoundingClientRect();
      ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      ray.setFromCamera(ndc, camera);
      const hit = mm.raycast(ray.ray, useView.getState().section);
      if (hit) c.setOrbitPoint(hit.point[0], hit.point[1], hit.point[2]);
    };
    el.addEventListener("pointerdown", onDown, true);
    return () => el.removeEventListener("pointerdown", onDown, true);
  }, [gl, camera]);

  useFrame(() => {
    const c = ref.current;
    if (!c || frame.current++ % 6) return;
    c.getPosition(_p);
    c.camera.getWorldDirection(_dir);
    const heading = ((Math.atan2(_dir.x, -_dir.z) * 180) / Math.PI + 360) % 360;
    useView.setState({ camera: { x: _p.x, y: _p.y, z: _p.z, heading } });
  });

  const size = sceneBox().getSize(new THREE.Vector3()).length();
  return (
    <CameraControls
      ref={ref}
      makeDefault
      smoothTime={0.16}
      draggingSmoothTime={0.05}
      minDistance={0.05}
      maxDistance={Math.max(20, size * 5)}
      dollyToCursor
      infinityDolly={false}
    />
  );
}
