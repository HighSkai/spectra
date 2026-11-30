/** Everything inside the canvas. */
import { Grid } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { Suspense, useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { api } from "../api";
import { liveCamera } from "../lib/live";
import { useApp } from "../state/app";
import { useMeasure } from "../state/measure";
import { useView } from "../state/view";
import { CollisionLoader } from "./CollisionLoader";
import { MeasurementsLayer } from "./Measurements";
import { Model } from "./Model";
import { OrbitNav } from "./OrbitNav";
import { Picker } from "./Picker";
import { SparkLayer, Splats } from "./Splats";
import { WalkNav } from "./WalkNav";

export const VIEWPORT_BG = "#232323";

function SectionBoxLines() {
  const section = useView((s) => s.section);
  const geom = useMemo(() => {
    const b = new THREE.Box3(new THREE.Vector3(...section.min), new THREE.Vector3(...section.max));
    return new THREE.EdgesGeometry(new THREE.BoxGeometry(...b.getSize(new THREE.Vector3()).toArray()));
  }, [section.min, section.max]);
  if (!section.enabled) return null;
  const c = section.min.map((v, i) => (v + section.max[i]) / 2) as [number, number, number];
  return (
    <lineSegments geometry={geom} position={c} renderOrder={25}>
      <lineBasicMaterial color="#ff9f1a" transparent opacity={0.8} depthTest={false} />
    </lineSegments>
  );
}

function Stats() {
  const acc = useRef({ t: 0, n: 0 });
  useFrame(({ camera }, dt) => {
    liveCamera.view.copy(camera.matrixWorldInverse);
    const a = acc.current;
    a.t += dt;
    a.n++;
    if (a.t >= 0.5) {
      useView.setState({ fps: Math.round(a.n / a.t) });
      a.t = 0;
      a.n = 0;
    }
  });
  return null;
}

/** Save a thumbnail for the start screen once the scene has drawn. */
function Thumbnail() {
  const gl = useThree((s) => s.gl);
  const ready = useView((s) => s.load.mesh >= 1 && (s.load.splatState === "ready" || !s.manifest?.assets.splats?.length));
  useEffect(() => {
    if (!ready) return;
    const t = setTimeout(() => {
      const id = useApp.getState().projectId;
      if (!id) return;
      const src = gl.domElement;
      const c = document.createElement("canvas");
      const w = 480;
      c.width = w;
      c.height = Math.round((w * 3) / 4);
      const ctx = c.getContext("2d")!;
      const sw = Math.min(src.width, (src.height * 4) / 3);
      const sh = (sw * 3) / 4;
      ctx.drawImage(src, (src.width - sw) / 2, (src.height - sh) / 2, sw, sh, 0, 0, c.width, c.height);
      c.toBlob((b) => b && void api.thumbnail(id, b).catch(() => undefined), "image/jpeg", 0.85);
    }, 2500);
    return () => clearTimeout(t);
  }, [ready, gl]);
  return null;
}

export function SceneRoot() {
  const manifest = useView((s) => s.manifest)!;
  const baseUrl = useView((s) => s.baseUrl);
  const layers = useView((s) => s.layers);
  const nav = useView((s) => s.nav);
  const collider = useView((s) => s.collider);
  const r3f = useThree();
  const a = manifest.assets;
  const tier = a.splats?.find((t) => t.id === "high") ?? a.splats?.[0];
  const meshUrl = a.measure?.url ?? a.mesh?.url;
  const floorY = manifest.floors[0]?.elevation ?? manifest.bounds?.min[1] ?? 0;

  // Dev-only bridge for automated checks.
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    (window as unknown as Record<string, unknown>).__spectra = { view: useView, measure: useMeasure, app: useApp, r3f };
  }, [r3f]);

  return (
    <>
      <color attach="background" args={[VIEWPORT_BG]} />
      <ambientLight intensity={0.55} />
      <hemisphereLight args={["#ffffff", "#666666", 1.3]} />
      <directionalLight position={[6, 12, 4]} intensity={1.6} />
      <directionalLight position={[-5, 4, -6]} intensity={0.5} />
      <Suspense fallback={null}>
        {meshUrl && <Model url={new URL(meshUrl, location.origin + baseUrl).pathname} />}
      </Suspense>
      <Suspense fallback={null}>{a.collision && <CollisionLoader url={baseUrl + a.collision.url} />}</Suspense>
      <SparkLayer />
      {tier && <Splats url={baseUrl + tier.url} visible={layers.splat} />}
      {layers.grid && (
        <Grid position={[0, floorY - 0.002, 0]} infiniteGrid cellSize={0.1} sectionSize={1} cellThickness={0.6}
              sectionThickness={1} cellColor="#363636" sectionColor="#4a4a4a" fadeDistance={45} fadeStrength={1.6}
              followCamera={false} />
      )}
      <SectionBoxLines />
      {nav === "walk" && collider ? <WalkNav /> : <OrbitNav />}
      <Picker />
      <MeasurementsLayer />
      <Stats />
      <Thumbnail />
    </>
  );
}
