/** Orbit / dollhouse mode: smooth camera-controls, ceiling cut away at the active floor. */
import { CameraControls } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { telemetry } from "../lib/live";
import { headingFromYaw } from "../lib/math";
import { roomAt } from "../lib/rooms";
import { floorById, useStore } from "../state/store";

const _target = new THREE.Vector3();
const _dir = new THREE.Vector3();

export function OrbitNav() {
  const ref = useRef<CameraControls>(null);
  const manifest = useStore((s) => s.manifest);
  const activeFloor = useStore((s) => s.activeFloor);
  const focus = useStore((s) => s.focus);
  const frame = useRef(0);
  const b = manifest?.bounds;
  const size = b ? Math.max(b.max[0] - b.min[0], b.max[2] - b.min[2], 4) : 10;

  // Glide from wherever the camera is (intro or walk mode) to an overview of the active floor.
  useEffect(() => {
    const c = ref.current;
    const m = useStore.getState().manifest;
    if (!c || !m?.bounds) return;
    const cam = c.camera;
    cam.getWorldDirection(_dir);
    c.setLookAt(cam.position.x, cam.position.y, cam.position.z,
      cam.position.x + _dir.x * 2, cam.position.y + _dir.y * 2, cam.position.z + _dir.z * 2, false);
    const floor = floorById(m, useStore.getState().activeFloor) ?? m.floors[0];
    const cx = (m.bounds.min[0] + m.bounds.max[0]) / 2;
    const cz = (m.bounds.min[2] + m.bounds.max[2]) / 2;
    const ty = (floor?.elevation ?? 0) + 0.4;
    const az = Math.atan2(cam.position.x - cx, cam.position.z - cz);
    const polar = THREE.MathUtils.degToRad(52);
    const pc = cam as THREE.PerspectiveCamera;
    const hfov = 2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(pc.fov / 2)) * pc.aspect);
    const dist = Math.max(size * 1.05, (size * 0.62) / Math.tan(hfov / 2)); // portrait screens need more distance
    c.setLookAt(cx + Math.sin(az) * Math.sin(polar) * dist, ty + Math.cos(polar) * dist,
      cz + Math.cos(az) * Math.sin(polar) * dist, cx, ty, cz, true);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Floor change: glide the orbit target to the new level.
  const firstFloor = useRef(true);
  useEffect(() => {
    const c = ref.current;
    const f = floorById(useStore.getState().manifest, activeFloor);
    if (firstFloor.current) {
      firstFloor.current = false;
      return;
    }
    if (!c || !f) return;
    c.getTarget(_target);
    c.getPosition(_dir);
    const dy = f.elevation + 0.4 - _target.y;
    c.setLookAt(_dir.x, _dir.y + dy, _dir.z, _target.x, _target.y + dy, _target.z, true);
  }, [activeFloor]);

  // Focus a room (room label click / rooms panel).
  useEffect(() => {
    const c = ref.current;
    const f = focus && floorById(useStore.getState().manifest, focus.floor);
    if (!c || !focus || !f) return;
    const d = Math.max(3.2, focus.radius * 2.4);
    c.getPosition(_dir);
    const az = Math.atan2(_dir.x - focus.x, _dir.z - focus.z);
    c.setLookAt(focus.x + Math.sin(az) * d * 0.7, f.elevation + d * 0.85, focus.z + Math.cos(az) * d * 0.7,
      focus.x, f.elevation + 0.3, focus.z, true);
  }, [focus]);

  useFrame(() => {
    const c = ref.current;
    const m = useStore.getState().manifest;
    if (!c || !m) return;
    c.getTarget(_target);
    c.camera.getWorldDirection(_dir);
    telemetry.heading = headingFromYaw(Math.atan2(-_dir.x, -_dir.z), m.northDeg ?? 0);
    telemetry.x = _target.x;
    telemetry.y = _target.y;
    telemetry.z = _target.z;
    if (frame.current++ % 10 === 0) {
      const s = useStore.getState();
      s.setCurrentRoom(roomAt(m.rooms, s.activeFloor, _target.x, _target.z));
    }
  });

  return (
    <CameraControls
      ref={ref}
      makeDefault
      smoothTime={0.45}
      draggingSmoothTime={0.14}
      minDistance={1.2}
      maxDistance={size * 2.6}
      maxPolarAngle={Math.PI * 0.49}
      dollyToCursor
    />
  );
}
