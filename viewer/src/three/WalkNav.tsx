/**
 * First-person walk: click to capture the mouse, WASD/arrows to move, Shift to run, Q/E down/up
 * the stairs are handled by the collider. The eye stays 1.6 m above the floor. While walking,
 * measuring tools pick at the crosshair in the middle of the view.
 */
import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { type Collider, DEFAULT_WALK, WalkBody } from "../lib/collision";
import { clamp, damp, dampAngle, easeInOutCubic } from "../lib/math";
import { useView } from "../state/view";
import type { SceneManifest } from "../types";

const MOUSE_SENS = 0.0022;
const PITCH_LIMIT = THREE.MathUtils.degToRad(84);
const GLIDE_SECONDS = 0.9;

/** A standing spot near (x, z) at the floor level closest to y. */
export function findSpawn(collider: Collider, m: SceneManifest, x: number, y: number, z: number): THREE.Vector3 {
  const b = m.bounds!;
  const floors = m.floors.length ? m.floors : [{ id: 0, name: "", elevation: b.min[1], ceiling: b.max[1], area: 0 }];
  const floor = floors.reduce((a, f) => (Math.abs(f.elevation - y) < Math.abs(a.elevation - y) ? f : a), floors[0]);
  const cands: [number, number][] = [[x, z]];
  for (let gx = b.min[0] + 0.4; gx <= b.max[0] - 0.4; gx += 0.5) {
    for (let gz = b.min[2] + 0.4; gz <= b.max[2] - 0.4; gz += 0.5) cands.push([gx, gz]);
  }
  cands.sort((a, c) => Math.hypot(a[0] - x, a[1] - z) - Math.hypot(c[0] - x, c[1] - z));
  const feet = new THREE.Vector3();
  for (const [px, pz] of cands) {
    const g = collider.groundBelow(px, floor.ceiling - 0.15, pz, floor.ceiling - floor.elevation + 0.5);
    if (g === null || Math.abs(g - floor.elevation) > 0.3) continue;
    feet.set(px, g, pz);
    if (collider.fits(feet, DEFAULT_WALK)) return feet;
  }
  return new THREE.Vector3(x, floor.elevation, z);
}

function isTyping(e: KeyboardEvent) {
  const t = e.target as HTMLElement | null;
  return !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable);
}

export function WalkNav() {
  const camera = useThree((s) => s.camera);
  const gl = useThree((s) => s.gl);
  const collider = useView((s) => s.collider);
  const body = useMemo(() => (collider ? new WalkBody(collider, DEFAULT_WALK) : null), [collider]);
  const look = useRef({ yaw: 0, pitch: 0, tYaw: 0, tPitch: 0 });
  const glide = useRef<{ t: number; pos: THREE.Vector3; quat: THREE.Quaternion } | null>(null);
  const keys = useRef(new Set<string>());
  const tmp = useMemo(() => ({ eye: new THREE.Vector3(), q: new THREE.Quaternion(), e: new THREE.Euler(0, 0, 0, "YXZ"), d: new THREE.Vector3() }), []);

  // Spawn where the camera was looking, then glide down to eye height.
  useEffect(() => {
    const m = useView.getState().manifest;
    if (!body || !collider || !m?.bounds) return;
    const e = new THREE.Euler().setFromQuaternion(camera.quaternion, "YXZ");
    look.current = { yaw: e.y, pitch: 0, tYaw: e.y, tPitch: 0 };
    camera.getWorldDirection(tmp.d);
    const hit = collider.raycast(camera.position, tmp.d, 200);
    const at = hit?.point ?? camera.position;
    const feet = findSpawn(collider, m, at.x, at.y, at.z);
    body.place(feet.x, feet.y, feet.z);
    glide.current = { t: 0, pos: camera.position.clone(), quat: camera.quaternion.clone() };
  }, [body]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const el = gl.domElement;
    const onKeyDown = (e: KeyboardEvent) => {
      if (!isTyping(e)) keys.current.add(e.code);
    };
    const onKeyUp = (e: KeyboardEvent) => keys.current.delete(e.code);
    const onBlur = () => keys.current.clear();
    const onMouseMove = (e: MouseEvent) => {
      if (document.pointerLockElement !== el) return;
      const l = look.current;
      l.tYaw -= e.movementX * MOUSE_SENS;
      l.tPitch = clamp(l.tPitch - e.movementY * MOUSE_SENS, -PITCH_LIMIT, PITCH_LIMIT);
    };
    const onPointerDown = (e: PointerEvent) => {
      if (e.button === 0 && document.pointerLockElement !== el) el.requestPointerLock?.();
    };
    const onLock = () => useView.setState({ pointerLocked: document.pointerLockElement === el });
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", onBlur);
    document.addEventListener("mousemove", onMouseMove);
    document.addEventListener("pointerlockchange", onLock);
    el.addEventListener("pointerdown", onPointerDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("mousemove", onMouseMove);
      document.removeEventListener("pointerlockchange", onLock);
      el.removeEventListener("pointerdown", onPointerDown);
      if (document.pointerLockElement === el) document.exitPointerLock();
      useView.setState({ pointerLocked: false });
      keys.current.clear();
    };
  }, [gl]);

  useFrame((_, delta) => {
    if (!body) return;
    const dt = Math.min(delta, 0.05);
    const m = useView.getState().manifest!;
    const l = look.current;
    l.yaw = dampAngle(l.yaw, l.tYaw, 30, dt);
    l.pitch = damp(l.pitch, l.tPitch, 30, dt);

    const k = keys.current;
    let ix = (k.has("KeyD") || k.has("ArrowRight") ? 1 : 0) - (k.has("KeyA") || k.has("ArrowLeft") ? 1 : 0);
    let iy = (k.has("KeyW") || k.has("ArrowUp") ? 1 : 0) - (k.has("KeyS") || k.has("ArrowDown") ? 1 : 0);
    const mag = Math.hypot(ix, iy);
    if (mag > 1) {
      ix /= mag;
      iy /= mag;
    }
    const speed = k.has("ShiftLeft") || k.has("ShiftRight") ? DEFAULT_WALK.runSpeed : DEFAULT_WALK.walkSpeed;
    const sin = Math.sin(l.yaw);
    const cos = Math.cos(l.yaw);
    const moving = !glide.current && useView.getState().pointerLocked;
    body.step(dt, moving ? (-sin * iy + cos * ix) * speed : 0, moving ? (-cos * iy - sin * ix) * speed : 0);
    if (m.bounds && body.feet.y < m.bounds.min[1] - 3) {
      const f = findSpawn(body.collider, m, body.feet.x, m.bounds.min[1], body.feet.z);
      body.place(f.x, f.y, f.z);
    }

    tmp.eye.set(body.feet.x, body.feet.y + DEFAULT_WALK.eyeHeight, body.feet.z);
    tmp.e.set(l.pitch, l.yaw, 0, "YXZ");
    tmp.q.setFromEuler(tmp.e);
    const g = glide.current;
    if (g) {
      g.t = Math.min(1, g.t + dt / GLIDE_SECONDS);
      const e = easeInOutCubic(g.t);
      camera.position.lerpVectors(g.pos, tmp.eye, e);
      camera.quaternion.slerpQuaternions(g.quat, tmp.q, e);
      if (g.t >= 1) glide.current = null;
    } else {
      camera.position.copy(tmp.eye);
      camera.quaternion.copy(tmp.q);
    }
  });

  return null;
}
