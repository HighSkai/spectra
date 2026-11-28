/** Mesh mode: dark fill + glowing feature edges + per-floor blueprint grid. */
import { useGLTF } from "@react-three/drei";
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { useStore } from "../state/store";
import { createEdgeMaterial, createFillMaterial, createGridMaterial, createScanPlaneMaterial } from "./materials";

const EDGE_ANGLE = 28; // degrees between faces before an edge is drawn

export function House({ url, meshRef }: { url: string; meshRef: React.RefObject<THREE.Group | null> }) {
  const gltf = useGLTF(url, false, true);
  const quality = useStore((s) => s.quality);
  const fill = useMemo(createFillMaterial, []);
  const edge = useMemo(createEdgeMaterial, []);

  const root = useMemo(() => {
    const group = new THREE.Group();
    const scene = gltf.scene.clone(true);
    scene.updateMatrixWorld(true);
    scene.traverse((o) => {
      const mesh = o as THREE.Mesh;
      if (!mesh.isMesh) return;
      mesh.material = fill;
      if (!mesh.geometry.attributes.normal) mesh.geometry.computeVertexNormals();
      const lines = new THREE.LineSegments(new THREE.EdgesGeometry(mesh.geometry, EDGE_ANGLE), edge);
      lines.renderOrder = 2;
      mesh.add(lines);
    });
    group.add(scene);
    return group;
  }, [gltf, fill, edge]);

  useEffect(() => {
    edge.uniforms.uIntensity.value = quality === "low" ? 0.8 : 1.0;
  }, [quality, edge]);

  useEffect(
    () => () => {
      root.traverse((o) => {
        if ((o as THREE.LineSegments).isLineSegments) (o as THREE.LineSegments).geometry.dispose();
      });
      fill.dispose();
      edge.dispose();
    },
    [root, fill, edge],
  );

  return <primitive object={root} ref={meshRef} />;
}

export function FloorGrids() {
  const manifest = useStore((s) => s.manifest);
  const bounds = manifest?.bounds;
  const grids = useMemo(() => {
    if (!manifest || !bounds) return [];
    const min = new THREE.Vector2(bounds.min[0], bounds.min[2]);
    const max = new THREE.Vector2(bounds.max[0], bounds.max[2]);
    const size = max.clone().sub(min).addScalar(2);
    return manifest.floors.map((f) => ({
      id: f.id,
      y: f.elevation + 0.012,
      material: createGridMaterial(min, max),
      geometry: new THREE.PlaneGeometry(size.x, size.y).rotateX(-Math.PI / 2),
      center: [(min.x + max.x) / 2, (min.y + max.y) / 2] as const,
    }));
  }, [manifest, bounds]);

  useEffect(() => () => grids.forEach((g) => (g.material.dispose(), g.geometry.dispose())), [grids]);

  return (
    <group>
      {grids.map((g) => (
        <mesh key={g.id} geometry={g.geometry} material={g.material} position={[g.center[0], g.y, g.center[1]]}
              renderOrder={1} />
      ))}
    </group>
  );
}

/** Translucent horizontal sheet at the scan line, only visible mid-transition. */
export function ScanPlane({ planeRef }: { planeRef: React.RefObject<THREE.Mesh | null> }) {
  const bounds = useStore((s) => s.manifest?.bounds);
  const material = useMemo(createScanPlaneMaterial, []);
  const geometry = useMemo(() => {
    if (!bounds) return null;
    const sx = bounds.max[0] - bounds.min[0] + 0.6;
    const sz = bounds.max[2] - bounds.min[2] + 0.6;
    return new THREE.PlaneGeometry(sx, sz).rotateX(-Math.PI / 2);
  }, [bounds]);
  if (!bounds || !geometry) return null;
  return (
    <mesh ref={planeRef} geometry={geometry} material={material} visible={false} renderOrder={3}
          position={[(bounds.min[0] + bounds.max[0]) / 2, 0, (bounds.min[2] + bounds.max[2]) / 2]} />
  );
}
