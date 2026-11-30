import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

/** All meshes of a loaded glTF merged into one geometry in world coordinates (position, optional normal). */
export function worldGeometry(root: THREE.Object3D, normals: boolean): THREE.BufferGeometry | null {
  const parts: THREE.BufferGeometry[] = [];
  root.updateMatrixWorld(true);
  root.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", mesh.geometry.attributes.position.clone());
    if (normals && mesh.geometry.attributes.normal) g.setAttribute("normal", mesh.geometry.attributes.normal.clone());
    if (mesh.geometry.index) g.setIndex(mesh.geometry.index.clone());
    g.applyMatrix4(mesh.matrixWorld);
    parts.push(g);
  });
  if (!parts.length) return null;
  if (parts.length === 1) return parts[0];
  const indexed = parts.every((p) => p.index);
  return mergeGeometries(indexed ? parts : parts.map((p) => (p.index ? p.toNonIndexed() : p)), false);
}
