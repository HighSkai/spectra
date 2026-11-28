/**
 * Drives the mesh <-> realistic scan line and the dollhouse clip height every frame.
 *
 * Convention: splat below the line, mesh above it. Going to realistic, the line
 * rises from the floor to the ceiling; going back to mesh, it sinks again.
 */
import { useFrame } from "@react-three/fiber";
import type { SplatMesh } from "@sparkjsdev/spark";
import { useRef } from "react";
import * as THREE from "three";
import { telemetry } from "../lib/live";
import { damp, easeInOutCubic, moveTowards } from "../lib/math";
import { QUALITY } from "../lib/quality";
import { floorById, useStore } from "../state/store";
import { shared } from "./materials";
import { splatUniforms } from "./Splats";

export const TRANSITION_SECONDS = 1.8;
const _target = new THREE.Vector3();

interface Props {
  houseRef: React.RefObject<THREE.Group | null>;
  splatRef: React.RefObject<SplatMesh | null>;
  planeRef: React.RefObject<THREE.Mesh | null>;
}

export function TransitionDriver({ houseRef, splatRef, planeRef }: Props) {
  const progress = useRef(0);
  const clip = useRef<number | null>(null);
  const far = useRef<number | null>(null);

  useFrame((state, delta) => {
    const dt = Math.min(delta, 0.1);
    const s = useStore.getState();
    const m = s.manifest;
    if (!m?.bounds) return;
    shared.uTime.value += dt;

    // Distance fade: in walk mode edges fade a fixed distance from the eye; in orbit mode the
    // whole house must stay visible, so the fade starts beyond the far side of the house.
    const edge = QUALITY[s.quality].edgeDistance;
    const size = Math.hypot(m.bounds.max[0] - m.bounds.min[0], m.bounds.max[2] - m.bounds.min[2]);
    const toTarget = state.camera.position.distanceTo(_target.set(telemetry.x, telemetry.y, telemetry.z));
    const farTarget = s.navMode === "orbit" ? Math.max(edge, (toTarget + size * 0.6) / 0.9) : edge;
    far.current = far.current === null ? farTarget : damp(far.current, farTarget, 3, dt);
    shared.uFar.value = far.current;

    const ready = s.load.splatState === "ready";
    const target = s.viewMode === "splat" && ready ? 1 : 0;
    progress.current = moveTowards(progress.current, target, dt / TRANSITION_SECONDS);
    const p = progress.current;

    const floor = floorById(m, s.activeFloor) ?? m.floors[0];
    const top = m.bounds.max[1] + 0.5;
    const clipTarget = s.navMode === "orbit" && floor ? floor.ceiling - 0.06 : top;
    clip.current = clip.current === null ? top : damp(clip.current, clipTarget, 4.5, dt);
    const clipY = clip.current;

    let lo: number;
    let hi: number;
    if (s.navMode === "walk" && floor) {
      lo = floor.elevation - 0.05;
      hi = floor.ceiling + 0.1;
    } else {
      lo = m.bounds.min[1] - 0.05;
      hi = Math.min(clipY, m.bounds.max[1]) + 0.05;
    }
    const scanY = p <= 0 ? -1e4 : p >= 1 ? 1e4 : lo + (hi - lo) * easeInOutCubic(p);

    shared.uScanY.value = scanY;
    shared.uClipY.value = clipY;

    const splat = splatRef.current;
    if (splat) {
      const changed = splatUniforms.scanY.value !== scanY || splatUniforms.clipY.value !== clipY;
      splatUniforms.scanY.value = scanY;
      splatUniforms.clipY.value = clipY;
      splat.visible = p > 0;
      if (changed && splat.visible) splat.updateVersion();
    }
    if (houseRef.current) houseRef.current.visible = p < 1;
    const plane = planeRef.current;
    if (plane) {
      plane.visible = p > 0 && p < 1;
      plane.position.y = scanY;
      (plane.material as THREE.ShaderMaterial).uniforms.uStrength.value = Math.sin(Math.PI * p);
    }
    telemetry.transition = p;
  });

  return null;
}
