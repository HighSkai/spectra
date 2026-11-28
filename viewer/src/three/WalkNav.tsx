/**
 * First-person walk mode: WASD/arrows + mouse look (pointer lock), Shift to run,
 * touch joystick + drag-to-look on phones. Movement eases in and out, the eye
 * stays locked 1.6 m above the floor, and the camera glides in when the mode starts.
 */
import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { DEFAULT_WALK, WalkBody } from "../lib/collision";
import { telemetry, touchInput } from "../lib/live";
import { clamp, dampAngle, damp, easeInOutCubic, headingFromYaw } from "../lib/math";
import { isTouchDevice } from "../lib/quality";
import { floorAt, roomAt } from "../lib/rooms";
import { useStore } from "../state/store";
import { findSpawn } from "./spawn";

const MOUSE_SENS = 0.0022;
const TOUCH_SENS = 0.0045;
const PITCH_LIMIT = THREE.MathUtils.degToRad(82);
const GLIDE_SECONDS = 1.2;

function isTyping(e: KeyboardEvent) {
  const t = e.target as HTMLElement | null;
  return !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable);
}

export function WalkNav() {
  const camera = useThree((s) => s.camera);
  const gl = useThree((s) => s.gl);
  const collider = useStore((s) => s.collider);
  const body = useMemo(() => (collider ? new WalkBody(collider, DEFAULT_WALK) : null), [collider]);
  const look = useRef({ yaw: 0, pitch: 0, tYaw: 0, tPitch: 0 });
  const glide = useRef<{ t: number; pos: THREE.Vector3; quat: THREE.Quaternion } | null>(null);
  const keys = useRef(new Set<string>());
  const drag = useRef<{ x: number; y: number; id: number } | null>(null);
  const frame = useRef(0);
  const tmp = useMemo(() => ({ eye: new THREE.Vector3(), q: new THREE.Quaternion(), e: new THREE.Euler(0, 0, 0, "YXZ") }), []);

  const startGlide = () => {
    glide.current = { t: 0, pos: camera.position.clone(), quat: camera.quaternion.clone() };
  };

  // Spawn where the orbit camera was looking, then glide down to eye height.
  useEffect(() => {
    const m = useStore.getState().manifest;
    if (!body || !collider || !m) return;
    const e = new THREE.Euler().setFromQuaternion(camera.quaternion, "YXZ");
    look.current = { yaw: e.y, pitch: 0, tYaw: e.y, tPitch: 0 };
    const feet = findSpawn(collider, m, useStore.getState().activeFloor, telemetry.x, telemetry.z);
    body.place(feet.x, feet.y, feet.z);
    startGlide();
  }, [body]); // eslint-disable-line react-hooks/exhaustive-deps

  // Teleports (floor selector, minimap clicks).
  useEffect(
    () =>
      useStore.subscribe((s, prev) => {
        if (!body || !collider || !s.manifest || !s.teleport || s.teleport === prev.teleport) return;
        const t = s.teleport;
        const feet = findSpawn(collider, s.manifest, t.floor, t.x ?? body.feet.x, t.z ?? body.feet.z);
        body.place(feet.x, feet.y, feet.z);
        startGlide();
      }),
    [body, collider], // eslint-disable-line react-hooks/exhaustive-deps
  );

  // Input.
  useEffect(() => {
    const el = gl.domElement;
    const touch = isTouchDevice();
    const setLocked = useStore.getState().setPointerLocked;
    const onKeyDown = (e: KeyboardEvent) => {
      if (!isTyping(e)) keys.current.add(e.code);
    };
    const onKeyUp = (e: KeyboardEvent) => keys.current.delete(e.code);
    const onBlur = () => keys.current.clear();
    const turn = (dx: number, dy: number, sens: number) => {
      const l = look.current;
      l.tYaw -= dx * sens;
      l.tPitch = clamp(l.tPitch - dy * sens, -PITCH_LIMIT, PITCH_LIMIT);
    };
    const onMouseMove = (e: MouseEvent) => {
      if (document.pointerLockElement === el) turn(e.movementX, e.movementY, MOUSE_SENS);
    };
    const onPointerDown = (e: PointerEvent) => {
      if (e.pointerType === "mouse" && !touch && document.pointerLockElement !== el) {
        el.requestPointerLock?.();
      } else if (e.pointerType !== "mouse" || touch) {
        drag.current = { x: e.clientX, y: e.clientY, id: e.pointerId };
      }
    };
    const onPointerMove = (e: PointerEvent) => {
      const d = drag.current;
      if (!d || d.id !== e.pointerId) return;
      turn(e.clientX - d.x, e.clientY - d.y, TOUCH_SENS);
      d.x = e.clientX;
      d.y = e.clientY;
    };
    const onPointerUp = (e: PointerEvent) => {
      if (drag.current?.id === e.pointerId) drag.current = null;
    };
    const onLockChange = () => setLocked(document.pointerLockElement === el);
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", onBlur);
    document.addEventListener("mousemove", onMouseMove);
    document.addEventListener("pointerlockchange", onLockChange);
    el.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("mousemove", onMouseMove);
      document.removeEventListener("pointerlockchange", onLockChange);
      el.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
      if (document.pointerLockElement === el) document.exitPointerLock();
      setLocked(false);
      keys.current.clear();
    };
  }, [gl]);

  useFrame((_, delta) => {
    if (!body) return;
    const dt = Math.min(delta, 0.05);
    const s = useStore.getState();
    const m = s.manifest!;
    const l = look.current;

    if (touchInput.lookDX || touchInput.lookDY) {
      l.tYaw -= touchInput.lookDX * TOUCH_SENS;
      l.tPitch = clamp(l.tPitch - touchInput.lookDY * TOUCH_SENS, -PITCH_LIMIT, PITCH_LIMIT);
      touchInput.lookDX = touchInput.lookDY = 0;
    }
    l.yaw = dampAngle(l.yaw, l.tYaw, 28, dt);
    l.pitch = damp(l.pitch, l.tPitch, 28, dt);

    const k = keys.current;
    let ix = (k.has("KeyD") || k.has("ArrowRight") ? 1 : 0) - (k.has("KeyA") || k.has("ArrowLeft") ? 1 : 0);
    let iy = (k.has("KeyW") || k.has("ArrowUp") ? 1 : 0) - (k.has("KeyS") || k.has("ArrowDown") ? 1 : 0);
    ix += touchInput.moveX;
    iy += touchInput.moveY;
    const mag = Math.hypot(ix, iy);
    if (mag > 1) {
      ix /= mag;
      iy /= mag;
    }
    const run = k.has("ShiftLeft") || k.has("ShiftRight");
    const speed = run ? DEFAULT_WALK.runSpeed : DEFAULT_WALK.walkSpeed;
    const sin = Math.sin(l.yaw);
    const cos = Math.cos(l.yaw);
    const moving = !glide.current;
    const wishX = moving ? (-sin * iy + cos * ix) * speed : 0;
    const wishZ = moving ? (-cos * iy - sin * ix) * speed : 0;
    body.step(dt, wishX, wishZ);

    if (m.bounds && body.feet.y < m.bounds.min[1] - 3) {
      const feet = findSpawn(body.collider, m, s.activeFloor);
      body.place(feet.x, feet.y, feet.z);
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

    telemetry.heading = headingFromYaw(l.yaw, m.northDeg ?? 0);
    telemetry.x = body.feet.x;
    telemetry.y = body.feet.y;
    telemetry.z = body.feet.z;
    if (frame.current++ % 8 === 0) {
      const f = floorAt(m.floors, body.feet.y + 0.1);
      if (f && f.id !== s.activeFloor) s.setActiveFloor(f.id);
      s.setCurrentRoom(f ? roomAt(m.rooms, f.id, body.feet.x, body.feet.z) : null);
    }
  });

  return null;
}
