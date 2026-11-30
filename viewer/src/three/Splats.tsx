/** The Gaussian splat (Spark). A world-space modifier hides splats outside the section box. */
import { useThree } from "@react-three/fiber";
import { SparkRenderer, SplatMesh, dyno } from "@sparkjsdev/spark";
import { useEffect, useState } from "react";
import { useView } from "../state/view";

export const splatClip = {
  minX: dyno.dynoFloat(-1e4),
  minY: dyno.dynoFloat(-1e4),
  minZ: dyno.dynoFloat(-1e4),
  maxX: dyno.dynoFloat(1e4),
  maxY: dyno.dynoFloat(1e4),
  maxZ: dyno.dynoFloat(1e4),
};

function makeModifier() {
  const u = splatClip;
  return dyno.dynoBlock({ gsplat: dyno.Gsplat }, { gsplat: dyno.Gsplat }, ({ gsplat }) => {
    if (!gsplat) throw new Error("splat modifier: missing input");
    const { center, opacity } = dyno.splitGsplat(gsplat).outputs;
    const { x, y, z } = dyno.split(center).outputs;
    const soft = dyno.dynoConst("float", 0.004);
    type F = dyno.DynoVal<"float">;
    const one = dyno.dynoConst("float", 1);
    const inside = (v: F, lo: F, hi: F): F =>
      dyno.mul(dyno.smoothstep(dyno.sub(lo, soft) as F, lo, v) as F, dyno.sub(one, dyno.smoothstep(hi, dyno.add(hi, soft) as F, v) as F) as F) as F;
    const keep = dyno.mul(dyno.mul(inside(x, u.minX, u.maxX), inside(y, u.minY, u.maxY)) as F, inside(z, u.minZ, u.maxZ)) as F;
    return { gsplat: dyno.combineGsplat({ gsplat, opacity: dyno.mul(opacity, keep) as F }) };
  });
}

/** One SparkRenderer for the canvas. */
export function SparkLayer() {
  const gl = useThree((s) => s.gl);
  const [spark, setSpark] = useState<SparkRenderer | null>(null);
  useEffect(() => {
    const s = new SparkRenderer({ renderer: gl, maxStdDev: Math.sqrt(8) });
    setSpark(s);
    return () => {
      (s as unknown as { dispose?: () => void }).dispose?.();
      setSpark(null);
    };
  }, [gl]);
  return spark ? <primitive object={spark} /> : null;
}

export function Splats({ url, visible }: { url: string; visible: boolean }) {
  const setLoad = useView((s) => s.setLoad);
  const [mesh, setMesh] = useState<SplatMesh | null>(null);

  useEffect(() => {
    let alive = true;
    setLoad({ splat: 0, splatState: "loading" });
    const m = new SplatMesh({
      url,
      worldModifier: makeModifier(),
      onProgress: (e: ProgressEvent) => {
        if (alive && e.lengthComputable && e.total > 0) setLoad({ splat: e.loaded / e.total });
      },
    });
    m.initialized
      .then(() => alive && setLoad({ splat: 1, splatState: "ready" }))
      .catch((err: unknown) => {
        console.error("splat load failed", err);
        if (alive) setLoad({ splatState: "error" });
      });
    setMesh(m);
    return () => {
      alive = false;
      m.dispose();
      setMesh(null);
    };
  }, [url, setLoad]);

  useEffect(() => {
    if (mesh) mesh.visible = visible;
  }, [mesh, visible]);

  // Section box -> modifier uniforms (and a re-run of the modifier).
  useEffect(
    () =>
      useView.subscribe((s, prev) => {
        if (s.section === prev.section || !mesh) return;
        applyClip(s.section.enabled, s.section.min, s.section.max);
        mesh.updateVersion();
      }),
    [mesh],
  );
  useEffect(() => {
    if (!mesh) return;
    const s = useView.getState().section;
    applyClip(s.enabled, s.min, s.max);
    mesh.updateVersion();
  }, [mesh]);

  return mesh ? <primitive object={mesh} /> : null;
}

function applyClip(on: boolean, min: number[], max: number[]) {
  const u = splatClip;
  u.minX.value = on ? min[0] : -1e4;
  u.minY.value = on ? min[1] : -1e4;
  u.minZ.value = on ? min[2] : -1e4;
  u.maxX.value = on ? max[0] : 1e4;
  u.maxY.value = on ? max[1] : 1e4;
  u.maxZ.value = on ? max[2] : 1e4;
}
