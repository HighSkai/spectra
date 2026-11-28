import { useThree } from "@react-three/fiber";
import type { SplatMesh } from "@sparkjsdev/spark";
import { Suspense, useEffect, useLayoutEffect, useRef, useState } from "react";
import type * as THREE from "three";
import { markerPositions, telemetry, touchInput, view } from "../lib/live";
import { useLive } from "../live/store";
import { QUALITY } from "../lib/quality";
import { useStore } from "../state/store";
import type { SceneManifest } from "../types";
import { CollisionLoader } from "./CollisionLoader";
import { DeviceMarkers } from "./DeviceMarkers";
import { Effects, PerfWatch } from "./Effects";
import { FloorGrids, House, ScanPlane } from "./House";
import { COLORS } from "./materials";
import { OrbitNav } from "./OrbitNav";
import { RoomOverlays } from "./RoomOverlays";
import { SparkLayer, Splats } from "./Splats";
import { TransitionDriver } from "./TransitionDriver";
import { WalkNav } from "./WalkNav";

function pickTier(m: SceneManifest, wanted: "low" | "high") {
  const tiers = m.assets.splats ?? [];
  return tiers.find((t) => t.id === wanted) ?? tiers.find((t) => t.id === "low") ?? tiers[0];
}

/** Rendered inside the Suspense boundary, so it mounts only once the mesh + collider have loaded. */
function MeshReady() {
  const setLoad = useStore((s) => s.setLoad);
  useEffect(() => setLoad({ mesh: 1 }), [setLoad]);
  return null;
}

export function SceneRoot() {
  const manifest = useStore((s) => s.manifest)!;
  const baseUrl = useStore((s) => s.baseUrl);
  const quality = useStore((s) => s.quality);
  const navMode = useStore((s) => s.navMode);
  const viewMode = useStore((s) => s.viewMode);
  const collider = useStore((s) => s.collider);
  const meshLoaded = useStore((s) => s.load.mesh >= 1);
  const camera = useThree((s) => s.camera) as THREE.PerspectiveCamera;
  const r3f = useThree();

  useEffect(() => {
    view.camera = camera;
    view.width = r3f.size.width;
    view.height = r3f.size.height;
  }, [camera, r3f.size.width, r3f.size.height]);

  // Dev-only bridge for automated checks: step frames deterministically, read state.
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    (window as unknown as Record<string, unknown>).__spectra = { store: useStore, live: useLive, markerPositions, r3f, splatRef, telemetry,
      touchInput };
  }, [r3f]);
  const houseRef = useRef<THREE.Group>(null);
  const splatRef = useRef<SplatMesh | null>(null);
  const planeRef = useRef<THREE.Mesh>(null);
  const [ready, setReady] = useState(false);
  const [preload, setPreload] = useState(false);

  // Start far out so the first orbit glide doubles as an intro.
  useLayoutEffect(() => {
    const b = manifest.bounds;
    if (b) {
      const cx = (b.min[0] + b.max[0]) / 2;
      const cz = (b.min[2] + b.max[2]) / 2;
      const size = Math.max(b.max[0] - b.min[0], b.max[2] - b.min[2], 4);
      camera.position.set(cx + size * 1.4, b.max[1] + size * 1.6, cz + size * 1.9);
      camera.lookAt(cx, b.min[1], cz);
      camera.far = Math.max(200, size * 12);
      camera.updateProjectionMatrix();
    }
    setReady(true);
  }, [manifest, camera]);

  // Load the splat in the background once the mesh is up, so the first transition is instant.
  useEffect(() => {
    if (!meshLoaded) return;
    const t = setTimeout(() => setPreload(true), 1200);
    return () => clearTimeout(t);
  }, [meshLoaded]);

  const tier = pickTier(manifest, QUALITY[quality].splatTier);
  const wantSplat = !!tier && (preload || viewMode === "splat");
  const a = manifest.assets;

  return (
    <>
      <color attach="background" args={[COLORS.bg]} />
      <Suspense fallback={null}>
        {a.mesh && <House url={baseUrl + a.mesh.url} meshRef={houseRef} />}
        {a.collision && <CollisionLoader url={baseUrl + a.collision.url} />}
        <MeshReady />
      </Suspense>
      <FloorGrids />
      <ScanPlane planeRef={planeRef} />
      <SparkLayer />
      {wantSplat && <Splats url={baseUrl + tier.url} splatRef={splatRef} />}
      <TransitionDriver houseRef={houseRef} splatRef={splatRef} planeRef={planeRef} />
      {ready && (navMode === "walk" && collider ? <WalkNav /> : <OrbitNav />)}
      <RoomOverlays />
      <DeviceMarkers />
      <Effects />
      <PerfWatch />
    </>
  );
}
