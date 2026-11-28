/**
 * Realistic mode: the Gaussian splat (Spark). A world-space modifier hides splats
 * above the scan line and above the dollhouse clip height, and tints the splats
 * right at the scan line cyan so the line glows.
 */
import { useThree } from "@react-three/fiber";
import { SparkRenderer, SplatMesh, dyno } from "@sparkjsdev/spark";
import { useEffect, useState } from "react";
import * as THREE from "three";
import { QUALITY } from "../lib/quality";
import { useStore } from "../state/store";
import { COLORS } from "./materials";

export const splatUniforms = {
  scanY: dyno.dynoFloat(1e4),
  clipY: dyno.dynoFloat(1e4),
  glow: dyno.dynoFloat(1),
};

const accent = new THREE.Color(COLORS.cyan);

function makeModifier() {
  const { scanY, clipY, glow } = splatUniforms;
  return dyno.dynoBlock({ gsplat: dyno.Gsplat }, { gsplat: dyno.Gsplat }, ({ gsplat }) => {
    if (!gsplat) throw new Error("splat modifier: missing input");
    const { center, rgb, opacity } = dyno.splitGsplat(gsplat).outputs;
    const y = dyno.split(center).outputs.y;
    const one = dyno.dynoConst("float", 1);
    const soft = dyno.dynoConst("float", 0.025);
    const belowScan = dyno.sub(one, dyno.smoothstep(dyno.sub(scanY, soft), dyno.add(scanY, soft), y));
    const belowClip = dyno.sub(one, dyno.smoothstep(dyno.sub(clipY, soft), clipY, y));
    const alpha = dyno.mul(opacity, dyno.mul(belowScan, belowClip));
    const dist = dyno.abs(dyno.sub(y, scanY));
    const band = dyno.mul(dyno.exp(dyno.mul(dist, dyno.dynoConst("float", -28))), glow);
    const tint = dyno.mul(dyno.dynoConst("vec3", new THREE.Vector3(accent.r, accent.g, accent.b)), band);
    return { gsplat: dyno.combineGsplat({ gsplat, opacity: alpha, rgb: dyno.add(rgb, tint) }) };
  });
}

/** One SparkRenderer for the canvas; quality changes update it in place. */
export function SparkLayer() {
  const gl = useThree((s) => s.gl);
  const quality = useStore((s) => s.quality);
  const [spark, setSpark] = useState<SparkRenderer | null>(null);
  useEffect(() => {
    const s = new SparkRenderer({ renderer: gl, maxStdDev: QUALITY[useStore.getState().quality].maxStdDev });
    setSpark(s);
    return () => {
      (s as unknown as { dispose?: () => void }).dispose?.();
      setSpark(null);
    };
  }, [gl]);
  useEffect(() => {
    if (spark) spark.maxStdDev = QUALITY[quality].maxStdDev;
  }, [spark, quality]);
  return spark ? <primitive object={spark} /> : null;
}

export function Splats({ url, splatRef }: { url: string; splatRef: React.RefObject<SplatMesh | null> }) {
  const setLoad = useStore((s) => s.setLoad);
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
    m.visible = false; // the transition driver shows it once realistic mode starts
    m.initialized
      .then(() => alive && setLoad({ splat: 1, splatState: "ready" }))
      .catch((err: unknown) => {
        console.error("splat load failed", err);
        if (alive) setLoad({ splatState: "error" });
      });
    splatRef.current = m;
    setMesh(m);
    return () => {
      alive = false;
      if (splatRef.current === m) splatRef.current = null;
      m.dispose();
      setMesh(null);
    };
  }, [url, setLoad, splatRef]);

  return mesh ? <primitive object={mesh} /> : null;
}
