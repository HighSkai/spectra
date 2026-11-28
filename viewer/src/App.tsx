import { Canvas } from "@react-three/fiber";
import { useEffect, useState } from "react";
import { dprFor } from "./lib/quality";
import { api, session } from "./live/api";
import { connectLive, useLive } from "./live/store";
import { loadManifest, sceneBaseUrl, sceneFromUrl } from "./scene/manifest";
import { useStore } from "./state/store";
import { SceneRoot } from "./three/SceneRoot";
import { Hud } from "./ui/Hud";
import { keyFromHash, PairScreen } from "./ui/PairScreen";

function useShortcuts() {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA")) return;
      const s = useStore.getState();
      const live = useLive.getState();
      if (e.code === "KeyR") s.toggleViewMode();
      else if (e.code === "KeyO") s.toggleNavMode();
      else if (e.code === "KeyD" && live.link !== "off") s.togglePanel("devices");
      else if (e.code === "KeyT" && live.link !== "off" && live.link !== "unpaired") live.openTimeline(!live.timeline.open);
      else if (e.code === "Escape" && live.placing) live.startPlacing(null);
      else if (e.code === "Escape" && s.panel === "device") {
        s.setPanel("devices");
        live.select(null);
      } else if (e.code === "Escape" && s.panel && !s.editor.drawing) s.setPanel(null);
      else if (/^Digit[1-9]$/.test(e.code)) {
        const f = s.manifest?.floors[Number(e.code.slice(5)) - 1];
        if (f) s.selectFloor(f.id);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

function Loading() {
  const load = useStore((s) => s.load);
  const manifest = useStore((s) => s.manifest);
  const [gone, setGone] = useState(false);
  const done = !!manifest && load.mesh >= 1;
  useEffect(() => {
    if (!done) return;
    const t = setTimeout(() => setGone(true), 900);
    return () => clearTimeout(t);
  }, [done]);
  if (gone) return null;
  return (
    <div className={`loading${done ? " done" : ""}`}>
      <div className="loading-inner">
        <div className="brand big"><span className="brand-mark" />SPECTRA</div>
        <div className="bar"><i style={{ transform: `scaleX(${manifest ? Math.max(0.04, load.mesh) : 0.04})` }} /></div>
        <div className="mono dim">{manifest ? `loading ${manifest.name}` : "reading scene"}</div>
      </div>
    </div>
  );
}

function ErrorScreen({ message }: { message: string }) {
  return (
    <div className="loading">
      <div className="loading-inner">
        <div className="brand big"><span className="brand-mark" />SPECTRA</div>
        <p className="error-text">{message}</p>
        <p className="mono dim">Open another scene with ?scene=&lt;name&gt;</p>
      </div>
    </div>
  );
}

export function App() {
  const manifest = useStore((s) => s.manifest);
  const error = useStore((s) => s.error);
  const quality = useStore((s) => s.quality);
  const [needPair, setNeedPair] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useShortcuts();

  useEffect(() => {
    let disconnect: (() => void) | undefined;
    let cancelled = false;
    (async () => {
      const name = sceneFromUrl();
      useStore.setState({ sceneName: name, baseUrl: sceneBaseUrl(name) });
      // A Phase 3 backend may want this browser paired before it serves the scan.
      let sess = await session();
      const key = keyFromHash();
      if (sess.backend && sess.auth && !sess.paired && key) {
        await api.pair(key).catch(() => undefined);
        sess = await session();
      }
      if (cancelled) return;
      if (sess.backend && sess.auth && !sess.paired) {
        useLive.getState().setLink("unpaired");
        setNeedPair(true);
        return;
      }
      setNeedPair(false);
      try {
        const m = await loadManifest(name);
        if (cancelled) return;
        useStore.getState().setManifest(m);
        document.title = `Spectra · ${m.name}`;
      } catch (e) {
        useStore.getState().setError((e as Error).message);
        return;
      }
      if (sess.backend) disconnect = connectLive();
    })();
    return () => {
      cancelled = true;
      disconnect?.();
    };
  }, [attempt]);

  if (needPair) return <PairScreen onPaired={() => setAttempt((a) => a + 1)} />;
  if (error) return <ErrorScreen message={error} />;

  return (
    <>
      <Canvas
        className="scene-canvas"
        flat
        dpr={dprFor(quality, window.devicePixelRatio || 1)}
        gl={{ antialias: false, powerPreference: "high-performance", stencil: false, alpha: false }}
        camera={{ fov: 68, near: 0.05, far: 300, position: [20, 20, 20] }}
      >
        {manifest && <SceneRoot />}
      </Canvas>
      {manifest && <Hud />}
      <Loading />
    </>
  );
}
