/** Bloom (glowing edges, scan line, hovered outlines) + SMAA; skipped entirely at Low quality. */
import { Bloom, EffectComposer, SMAA } from "@react-three/postprocessing";
import { PerformanceMonitor } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useRef } from "react";
import { HalfFloatType } from "three";
import { telemetry } from "../lib/live";
import { QUALITY } from "../lib/quality";
import { useStore } from "../state/store";

export function Effects() {
  const quality = useStore((s) => s.quality);
  const q = QUALITY[quality];
  if (!q.bloom) return null;
  const bloom = <Bloom mipmapBlur intensity={0.85} luminanceThreshold={0.92} luminanceSmoothing={0.2} radius={0.7} />;
  return q.smaa ? (
    <EffectComposer multisampling={0} frameBufferType={HalfFloatType}>
      {bloom}
      <SMAA />
    </EffectComposer>
  ) : (
    <EffectComposer multisampling={0} frameBufferType={HalfFloatType}>
      {bloom}
    </EffectComposer>
  );
}

/** FPS readout + automatic quality step-down when the frame rate can't keep up. */
export function PerfWatch() {
  const acc = useRef({ frames: 0, time: 0 });
  useFrame((_, dt) => {
    const a = acc.current;
    a.frames++;
    a.time += dt;
    if (a.time >= 0.5) {
      telemetry.fps = a.frames / a.time;
      a.frames = 0;
      a.time = 0;
    }
  });
  return (
    <PerformanceMonitor
      bounds={(refresh) => (refresh > 90 ? [50, 90] : [27, 60])}
      flipflops={3}
      onDecline={() => {
        const s = useStore.getState();
        if (s.autoQuality && s.quality !== "low") s.degradeQuality();
      }}
    />
  );
}
