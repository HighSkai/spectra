/**
 * Live devices in the house: Wi-Fi in cyan, Bluetooth in violet. Each marker is a glowing orb with
 * ripples whose reach follows signal strength and whose speed follows activity; it dims when idle and
 * fades when offline. Drag a marker (orbit mode) to pin it; ESPresense nodes show as small diamonds.
 */
import { useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { api } from "../live/api";
import { COLORS, markerAlpha, positionAt, pulseHz, signalStrength, spread, visible } from "../live/logic";
import { useLive } from "../live/store";
import type { Device } from "../live/types";
import { markerPositions, telemetry } from "../lib/live";
import { damp } from "../lib/math";
import { floorById, useStore } from "../state/store";
import { createFootprintMaterial, createOccluderMaterial, createOrbMaterial } from "./markerMaterials";

const QUAD = new THREE.PlaneGeometry(1, 1);
const DISC = new THREE.PlaneGeometry(2, 2).rotateX(-Math.PI / 2);
const HIT = new THREE.SphereGeometry(1, 10, 8);
const OFFLINE = new THREE.Color("#8a96a8");
const _v = new THREE.Vector3();
const _plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
const _ray = new THREE.Raycaster();
const _ndc = new THREE.Vector2();

interface Spot {
  device: Device;
  x: number;
  y: number;
  z: number;
  floor: number | null;
  accuracy: number;
  method: string;
}

function floorY(floor: number | null): number {
  const m = useStore.getState().manifest;
  return floorById(m, floor ?? m?.floors[0]?.id ?? 0)?.elevation ?? 0;
}

/** Where every visible device should be drawn right now (live, or at the timeline's time). */
function useSpots(): Spot[] {
  const devices = useLive((s) => s.devices);
  const filters = useLive((s) => s.filters);
  const t = useLive((s) => s.timeline.t);
  const tracks = useLive((s) => s.timeline.data?.tracks);
  return useMemo(() => {
    const spots: Spot[] = [];
    for (const d of Object.values(devices)) {
      if (!visible(d, filters)) continue;
      if (t !== null) {
        const p = positionAt(tracks?.[d.id], t);
        if (p) spots.push({ device: d, x: p[1], y: p[2], z: p[3], floor: p[4], accuracy: p[6], method: p[7] });
      } else if (d.position) {
        const p = d.position;
        spots.push({ device: d, x: p.x, y: p.y, z: p.z, floor: p.floor, accuracy: p.accuracy, method: p.method });
      }
    }
    // Devices placed at a room's centre would sit on top of each other and under the room label: fan them out.
    const groups = new Map<string, Spot[]>();
    for (const s of spots) {
      if (s.method !== "hint" && s.method !== "room") continue;
      const key = `${s.x.toFixed(2)},${s.z.toFixed(2)},${s.floor}`;
      groups.set(key, [...(groups.get(key) ?? []), s]);
    }
    for (const g of groups.values()) {
      g.sort((a, b) => a.device.id.localeCompare(b.device.id));
      g.forEach((s, i) => {
        const [dx, dz] = spread(s.device.id, i, g.length, Math.min(0.9 + g.length * 0.08, 1.5));
        s.x += dx;
        s.z += dz;
      });
    }
    return spots;
  }, [devices, filters, t, tracks]);
}

function Marker({ spot }: { spot: Spot }) {
  const { device: d } = spot;
  const group = useRef<THREE.Group>(null);
  const foot = useRef<THREE.Mesh>(null);
  const color = d.kind === "ble" ? COLORS.ble : COLORS.wifi;
  const orb = useMemo(() => createOrbMaterial(color), [color]);
  const xray = useMemo(() => createOrbMaterial(color, true), [color]);
  const footMat = useMemo(() => createFootprintMaterial(color), [color]);
  const stemGeo = useMemo(() => new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]),
    []);
  const stemMat = useMemo(() => new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.25,
    depthWrite: false, toneMapped: false }), [color]);
  const stem = useMemo(() => {
    const line = new THREE.Line(stemGeo, stemMat);
    line.renderOrder = 18;
    line.frustumCulled = false;
    return line;
  }, [stemGeo, stemMat]);
  const selected = useLive((s) => s.selected === d.id);
  const hovered = useLive((s) => s.hovered === d.id);
  const dragging = useLive((s) => s.dragging === d.id);
  const ghost = useRef<THREE.Vector3 | null>(null);
  const { camera, gl, controls } = useThree();
  const navMode = useStore((s) => s.navMode);
  const first = useRef(true);

  useEffect(() => {
    if (group.current) markerPositions.set(d.id, group.current.position);
    return () => {
      markerPositions.delete(d.id);
    };
  }, [d.id]);
  useEffect(() => () => {
    orb.dispose();
    xray.dispose();
    footMat.dispose();
    stemGeo.dispose();
    stemMat.dispose();
  }, [orb, xray, footMat, stemGeo, stemMat]);

  useFrame((state, dt) => {
    const g = group.current;
    if (!g) return;
    const target = ghost.current ?? _v.set(spot.x, spot.y, spot.z);
    if (first.current) {
      g.position.copy(target);
      first.current = false;
    } else {
      const k = ghost.current ? 18 : 4;
      g.position.set(damp(g.position.x, target.x, k, dt), damp(g.position.y, target.y, k, dt),
        damp(g.position.z, target.z, k, dt));
    }
    const dist = camera.position.distanceTo(g.position);
    const size = Math.max(0.7, dist * 0.06); // never smaller than ~3.5% of the view height
    const live = useLive.getState();
    const birthAt = live.births[d.id];
    const birth = birthAt ? (performance.now() - birthAt) / 2600 : -1;
    const alpha = markerAlpha(d) * (live.timeline.t !== null ? 0.85 : 1);
    for (const m of [orb, xray]) {
      const u = m.uniforms;
      u.uTime.value = state.clock.elapsedTime;
      u.uPulse.value = pulseHz(d);
      u.uStrength.value = signalStrength(d);
      u.uHot.value = selected || hovered || dragging ? 1 : 0;
      u.uBirth.value = birth > 1 ? -1 : birth;
      u.uSize.value = size;
      (u.uColor.value as THREE.Color).set(d.online ? color : OFFLINE);
    }
    orb.uniforms.uAlpha.value = alpha;
    xray.uniforms.uAlpha.value = alpha * (selected || hovered ? 0.5 : 0.16);
    const fy = floorY(spot.floor) + 0.03;
    if (foot.current) {
      const r = Math.min(Math.max(spot.accuracy, 0.25), 6);
      foot.current.position.set(g.position.x, fy, g.position.z);
      foot.current.scale.setScalar(r);
      foot.current.visible = spot.method !== "pin" && spot.method !== "node" && spot.accuracy > 0.35;
      // The uncertainty ring is loud only for the device you are looking at; the rest stay faint.
      (footMat.uniforms.uAlpha as THREE.IUniform).value = alpha * (selected || hovered || dragging ? 0.8 : spot.method === "near" ? 0.12 : 0.22);
    }
    const pos = stemGeo.attributes.position as THREE.BufferAttribute;
    pos.setXYZ(0, g.position.x, fy, g.position.z);
    pos.setXYZ(1, g.position.x, g.position.y, g.position.z);
    pos.needsUpdate = true;
    stemMat.opacity = 0.28 * alpha;
  });

  // Drag to pin: press on the orb, move across the floor, release. A press without a move selects.
  const onDown = (e: ThreeEvent<PointerEvent>) => {
    e.stopPropagation();
    const live = useLive.getState();
    if (live.placing) return;
    if (navMode !== "orbit" || live.timeline.t !== null) {
      live.select(d.id);
      return;
    }
    const cc = controls as unknown as { enabled: boolean } | null;
    if (cc) cc.enabled = false;
    const startX = e.nativeEvent.clientX;
    const startY = e.nativeEvent.clientY;
    const floor = spot.floor ?? useStore.getState().activeFloor;
    const elevation = floorY(floor);
    let moved = false;
    const height = Math.max(spot.y - elevation, 0.6);
    const move = (ev: PointerEvent) => {
      if (!moved && Math.hypot(ev.clientX - startX, ev.clientY - startY) < 6) return;
      if (!moved) {
        moved = true;
        live.setDragging(d.id);
      }
      const rect = gl.domElement.getBoundingClientRect();
      _ndc.set(((ev.clientX - rect.left) / rect.width) * 2 - 1, -((ev.clientY - rect.top) / rect.height) * 2 + 1);
      _ray.setFromCamera(_ndc, camera);
      _plane.constant = -(elevation + height); // drag at the orb's own height, so it stays under the cursor
      const hit = new THREE.Vector3();
      if (_ray.ray.intersectPlane(_plane, hit)) ghost.current = hit;
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      if (cc) cc.enabled = true;
      const g = ghost.current;
      useLive.getState().setDragging(null);
      if (!moved || !g) {
        useLive.getState().select(d.id);
        ghost.current = null;
        return;
      }
      api.pin(d.id, g.x, g.z, floor, g.y)
        .then((dev) => useLive.getState().upsert(dev))
        .catch(() => undefined)
        .finally(() => setTimeout(() => (ghost.current = null), 300));
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  return (
    <>
      <group ref={group}>
        <mesh geometry={QUAD} material={orb} renderOrder={20} frustumCulled={false} />
        <mesh geometry={QUAD} material={xray} renderOrder={21} frustumCulled={false} />
        <mesh geometry={HIT} scale={0.32} onPointerDown={onDown}
              onPointerOver={(e) => { e.stopPropagation(); useLive.getState().hover(d.id); document.body.style.cursor = "pointer"; }}
              onPointerOut={() => { useLive.getState().hover(null); document.body.style.cursor = ""; }}>
          <meshBasicMaterial transparent opacity={0} depthWrite={false} colorWrite={false} />
        </mesh>
      </group>
      <mesh ref={foot} geometry={DISC} material={footMat} renderOrder={19} />
      <primitive object={stem} />
    </>
  );
}

function NodeMarkers() {
  const nodes = useLive((s) => s.nodes);
  const show = useLive((s) => s.showNodes || s.placing?.kind === "node");
  const activeFloor = useStore((s) => s.activeFloor);
  const navMode = useStore((s) => s.navMode);
  const geo = useMemo(() => new THREE.OctahedronGeometry(0.11, 0), []);
  const mat = useMemo(() => new THREE.MeshBasicMaterial({ color: new THREE.Color(COLORS.ble).multiplyScalar(1.6),
    wireframe: true, transparent: true, opacity: 0.7, toneMapped: false }), []);
  if (!show || navMode !== "orbit") return null;
  return (
    <group>
      {Object.values(nodes).filter((n) => n.position && (n.position.floor ?? activeFloor) === activeFloor).map((n) => (
        <group key={n.id} position={[n.position!.x, n.position!.y, n.position!.z]}>
          <mesh geometry={geo} material={mat} scale={n.online ? 1 : 0.7} renderOrder={17} />
        </group>
      ))}
    </group>
  );
}

/** Click on the floor to place the device or node chosen in the panel. */
function PlacementPlane() {
  const placing = useLive((s) => s.placing);
  const activeFloor = useStore((s) => s.activeFloor);
  const bounds = useStore((s) => s.manifest?.bounds);
  const [cursor, setCursor] = useState<THREE.Vector3 | null>(null);
  const ringMat = useMemo(() => createFootprintMaterial(placing?.kind === "node" ? COLORS.ble : COLORS.wifi),
    [placing?.kind]);
  if (!placing) return null;
  const y = floorY(activeFloor);
  const size = bounds ? Math.max(bounds.max[0] - bounds.min[0], bounds.max[2] - bounds.min[2]) + 8 : 60;
  const place = (e: ThreeEvent<MouseEvent>) => {
    if (e.delta > 4) return;
    e.stopPropagation();
    const { x, z } = e.point;
    const p = useLive.getState().placing;
    useLive.getState().startPlacing(null);
    if (!p) return;
    if (p.kind === "device") {
      api.pin(p.id, x, z, activeFloor).then((d) => useLive.getState().upsert(d)).catch(() => undefined);
    } else {
      api.patchNode(p.id, { position: { x, z, floor: activeFloor, y: y + 1.2 } }).catch(() => undefined);
    }
  };
  return (
    <group>
      <mesh rotation-x={-Math.PI / 2} position={[0, y + 0.02, 0]} onClick={place}
            onPointerMove={(e) => setCursor(e.point.clone())} onPointerLeave={() => setCursor(null)}>
        <planeGeometry args={[size * 2, size * 2]} />
        <meshBasicMaterial visible={false} />
      </mesh>
      {cursor && <mesh geometry={DISC} material={ringMat} position={[cursor.x, y + 0.04, cursor.z]} scale={0.35} />}
    </group>
  );
}

/** In realistic mode the mesh is hidden; this keeps its depth so walls still hide markers behind them. */
function Occluder() {
  const collider = useStore((s) => s.collider);
  const mat = useMemo(() => createOccluderMaterial(), []);
  const ref = useRef<THREE.Mesh>(null);
  useFrame(() => {
    if (ref.current) ref.current.visible = telemetry.transition > 0.5;
  });
  if (!collider) return null;
  return <mesh ref={ref} geometry={collider.geometry} material={mat} renderOrder={5} />;
}

export function DeviceMarkers() {
  const spots = useSpots();
  const navMode = useStore((s) => s.navMode);
  const activeFloor = useStore((s) => s.activeFloor);
  const link = useLive((s) => s.link);
  if (link === "off" || link === "unpaired") return null;
  // In the dollhouse only the active floor's devices show; walking, you see everything (through walls, faintly).
  const shown = navMode === "orbit" ? spots.filter((s) => s.floor === null || s.floor === activeFloor) : spots;
  return (
    <group>
      <Occluder />
      {shown.map((s) => <Marker key={s.device.id} spot={s} />)}
      <NodeMarkers />
      <PlacementPlane />
    </group>
  );
}
