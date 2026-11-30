/** The LiDAR mesh: drawn shaded / wireframe / x-ray, clipped by the section box, and picked for measuring. */
import { useGLTF } from "@react-three/drei";
import { useThree } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { useView } from "../state/view";
import { worldGeometry } from "./geometry";
import { MeasureMesh } from "./MeasureMesh";

const EDGE_ANGLE = 32;
const MAX_EDGE_TRIS = 600_000;

export const clipPlanes = [0, 1, 2, 3, 4, 5].map(() => new THREE.Plane());

function updateClip(enabled: boolean, min: number[], max: number[]) {
  const axes = [new THREE.Vector3(1, 0, 0), new THREE.Vector3(0, 1, 0), new THREE.Vector3(0, 0, 1)];
  for (let i = 0; i < 3; i++) {
    // keep x >= min (normal +axis, constant -min) and x <= max (normal -axis, constant max)
    clipPlanes[i * 2].set(axes[i], enabled ? -min[i] : 1e5);
    clipPlanes[i * 2 + 1].set(axes[i].clone().negate(), enabled ? max[i] : 1e5);
  }
}

export function Model({ url }: { url: string }) {
  const gltf = useGLTF(url);
  const gl = useThree((s) => s.gl);
  const layers = useView((s) => s.layers);
  const section = useView((s) => s.section);

  const geometry = useMemo(() => {
    const g = worldGeometry(gltf.scene, true);
    if (g && !g.attributes.normal) g.computeVertexNormals();
    return g;
  }, [gltf]);

  useEffect(() => {
    if (!geometry) {
      useView.getState().setLoad({ measure: "error" });
      return;
    }
    useView.setState({ measureMesh: new MeasureMesh(geometry) });
    useView.getState().setLoad({ mesh: 1, measure: "ready" });
    return () => useView.setState({ measureMesh: null });
  }, [geometry]);

  const edges = useMemo(() => {
    if (!geometry) return null;
    const tris = (geometry.index ? geometry.index.count : geometry.attributes.position.count) / 3;
    return tris <= MAX_EDGE_TRIS ? new THREE.EdgesGeometry(geometry, EDGE_ANGLE) : null;
  }, [geometry]);

  const mats = useMemo(
    () => ({
      shaded: new THREE.MeshStandardMaterial({
        // Flat shading: face normals, so scans with shared or flipped vertices never shade black.
        color: "#bfbfbf", roughness: 0.92, metalness: 0, side: THREE.DoubleSide, flatShading: true,
        polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1, clippingPlanes: clipPlanes,
      }),
      wire: new THREE.MeshBasicMaterial({ color: "#a8a8a8", wireframe: true, transparent: true, opacity: 0.35,
        clippingPlanes: clipPlanes }),
      xray: new THREE.MeshBasicMaterial({ color: "#7fb2ff", transparent: true, opacity: 0.14, depthWrite: false,
        side: THREE.DoubleSide, clippingPlanes: clipPlanes }),
      edge: new THREE.LineBasicMaterial({ color: "#262626", clippingPlanes: clipPlanes }),
      edgeLight: new THREE.LineBasicMaterial({ color: "#8ab4ff", transparent: true, opacity: 0.55, clippingPlanes: clipPlanes }),
    }),
    [],
  );

  useEffect(() => {
    gl.localClippingEnabled = true;
  }, [gl]);
  useEffect(() => updateClip(section.enabled, section.min, section.max), [section]);
  useEffect(() => {
    const o = layers.meshOpacity;
    mats.shaded.transparent = o < 1;
    mats.shaded.opacity = o;
    mats.shaded.depthWrite = o >= 1;
    mats.shaded.needsUpdate = true;
  }, [layers.meshOpacity, mats]);
  useEffect(() => () => Object.values(mats).forEach((m) => m.dispose()), [mats]);
  useEffect(() => () => edges?.dispose(), [edges]);

  if (!geometry) return null;
  const style = layers.meshStyle;
  const material = style === "wire" ? mats.wire : style === "xray" ? mats.xray : mats.shaded;
  return (
    <group visible={layers.mesh}>
      <mesh geometry={geometry} material={material} renderOrder={style === "xray" ? 5 : 0} />
      {edges && style !== "wire" && (
        <lineSegments geometry={edges} material={style === "xray" ? mats.edgeLight : mats.edge} renderOrder={6} />
      )}
    </group>
  );
}
