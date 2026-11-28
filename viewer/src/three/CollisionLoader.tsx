/** Loads collision.glb, builds the BVH collider and the per-floor plan slices for the minimap. */
import { useGLTF } from "@react-three/drei";
import { useEffect } from "react";
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { Collider } from "../lib/collision";
import { sliceAtHeight } from "../lib/floorplan";
import { useStore } from "../state/store";

export function CollisionLoader({ url }: { url: string }) {
  const gltf = useGLTF(url);
  const floors = useStore((s) => s.manifest?.floors);
  const setCollider = useStore((s) => s.setCollider);

  useEffect(() => {
    if (!floors) return;
    const parts: THREE.BufferGeometry[] = [];
    gltf.scene.updateMatrixWorld(true);
    gltf.scene.traverse((o) => {
      const mesh = o as THREE.Mesh;
      if (!mesh.isMesh) return;
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", mesh.geometry.attributes.position.clone());
      if (mesh.geometry.index) g.setIndex(mesh.geometry.index.clone());
      g.applyMatrix4(mesh.matrixWorld);
      parts.push(g.index ? g : g.toNonIndexed());
    });
    if (!parts.length) return;
    const merged = parts.length === 1 ? parts[0] : mergeGeometries(parts, false);
    if (!merged) return;
    const collider = new Collider(merged);
    const pos = merged.attributes.position.array as ArrayLike<number>;
    const idx = merged.index ? (merged.index.array as ArrayLike<number>) : null;
    const plans: Record<number, Float32Array> = {};
    for (const f of floors) {
      plans[f.id] = sliceAtHeight(pos, idx, Math.min(f.elevation + 1.1, f.ceiling - 0.25));
    }
    setCollider(collider, plans);
  }, [gltf, floors, setCollider]);

  return null;
}
