/** Loads collision.glb (simplified mesh) and builds the walk-mode collider. */
import { useGLTF } from "@react-three/drei";
import { useEffect } from "react";
import { Collider } from "../lib/collision";
import { useView } from "../state/view";
import { worldGeometry } from "./geometry";

export function CollisionLoader({ url }: { url: string }) {
  const gltf = useGLTF(url);
  useEffect(() => {
    const g = worldGeometry(gltf.scene, false);
    if (g) useView.setState({ collider: new Collider(g) });
    return () => useView.setState({ collider: null });
  }, [gltf]);
  return null;
}
