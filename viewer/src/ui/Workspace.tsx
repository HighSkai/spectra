/** The project workspace: menus, options, tools, viewport, panels, status bar. */
import { Canvas } from "@react-three/fiber";
import { useEffect, useRef, useState } from "react";
import { projectBase } from "../api";
import { useApp } from "../state/app";
import { useMeasure } from "../state/measure";
import { useView } from "../state/view";
import { SceneRoot } from "../three/SceneRoot";
import type { SceneManifest } from "../types";
import { Icon } from "./Icons";
import { MenuBar } from "./MenuBar";
import { OptionsBar } from "./OptionsBar";
import { LayersPanel, MeasurementsPanel, ProcessPanel, PropertiesPanel } from "./Panels";
import { StatusBar } from "./StatusBar";
import { Toolbar } from "./Toolbar";
import { ViewCube } from "./ViewCube";

/** Load web/scene.json whenever the project's "Build scene" step has (re)run. */
function useScene() {
  const project = useApp((s) => s.project);
  const generated = project?.steps.find((s) => s.id === "web")?.done;
  const [key, setKey] = useState<string | null>(null);
  const current = useRef<string | null>(null);
  useEffect(() => {
    if (!project || !generated) {
      useView.getState().reset(null, "");
      current.current = null;
      setKey(null);
      return;
    }
    let cancelled = false;
    const base = projectBase(project.id);
    void fetch(`${base}scene.json`, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`scene.json: HTTP ${r.status}`))))
      .then((m: SceneManifest) => {
        if (cancelled) return;
        m.floors ??= [];
        // Only a rebuilt scene (new "generated" stamp) resets the view; other refreshes keep it.
        const k = `${project.id}:${m.generated}`;
        if (current.current !== k) {
          current.current = k;
          useView.getState().reset(m, base);
          setKey(k);
        }
      })
      .catch((e: Error) => !cancelled && useView.setState({ sceneError: e.message }));
    return () => {
      cancelled = true;
    };
  }, [project?.id, generated, project?.modified]); // eslint-disable-line react-hooks/exhaustive-deps
  return key;
}

function Placeholder() {
  const project = useApp((s) => s.project);
  const job = useApp((s) => s.job);
  const error = useView((s) => s.sceneError);
  const busy = job?.state === "running" || job?.state === "queued";
  return (
    <div className="placeholder">
      <Icon.process size={40} />
      {error ? <p>{error}</p> : busy ? (
        <>
          <p>Processing <b>{project?.name}</b></p>
          <p className="dim">{job?.steps[job.current]?.title ?? "Queued"}: {job?.message || "starting"}</p>
          <div className="progress wide"><i style={{ width: `${Math.round((job?.progress ?? 0) * 100)}%` }} /></div>
        </>
      ) : (
        <>
          <p>This project hasn't been processed yet.</p>
          <button className="btn primary" onClick={() => void useApp.getState().process()}>Process now</button>
        </>
      )}
    </div>
  );
}

function Viewport() {
  const manifest = useView((s) => s.manifest);
  const sceneKey = useScene();
  const load = useView((s) => s.load);
  const nav = useView((s) => s.nav);
  const locked = useView((s) => s.pointerLocked);
  const tool = useMeasure((s) => s.tool);
  const loading = !!manifest && (load.mesh < 1 || (load.splatState === "loading" && load.splat < 1));
  return (
    <div className={`viewport${tool !== "navigate" ? " measuring" : ""}`}>
      {manifest && sceneKey ? (
        <>
          <Canvas
            key={sceneKey}
            flat
            dpr={Math.min(window.devicePixelRatio || 1, 1.75)}
            gl={{ antialias: true, powerPreference: "high-performance", stencil: false, alpha: false, preserveDrawingBuffer: true }}
            camera={{ fov: 50, near: 0.02, far: 500, position: [12, 10, 12] }}
          >
            <SceneRoot />
          </Canvas>
          <ViewCube />
          {nav === "walk" && <div className="crosshair" />}
          {nav === "walk" && !locked && <div className="walk-hint">Click to look around · WASD to move · Esc to stop</div>}
          {loading && (
            <div className="vp-loading">
              <div className="progress"><i style={{ width: `${Math.round((load.mesh < 1 ? 0.3 : load.splat) * 100)}%` }} /></div>
              <span>{load.mesh < 1 ? "Loading the LiDAR mesh" : "Loading the splat"}</span>
            </div>
          )}
        </>
      ) : (
        <Placeholder />
      )}
    </div>
  );
}

export function Workspace() {
  const panels = useApp((s) => s.prefs.panels);
  const width = useApp((s) => s.prefs.panelWidth);
  const [hidden, setHidden] = useState(false);
  const projectId = useApp((s) => s.projectId);

  useEffect(() => {
    if (projectId) void useMeasure.getState().load(projectId);
    return () => useMeasure.getState().clear();
  }, [projectId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (e.key === "Tab" && !(t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT"))) {
        e.preventDefault();
        setHidden((h) => !h);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const any = panels.layers || panels.measurements || panels.properties || panels.process;
  const startDrag = (e: React.PointerEvent) => {
    const x0 = e.clientX;
    const w0 = width;
    const move = (ev: PointerEvent) => useApp.getState().setPrefs({ panelWidth: Math.max(240, Math.min(520, w0 - (ev.clientX - x0))) });
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  return (
    <div className="workspace" style={{ ["--dock" as string]: hidden || !any ? "0px" : `${width}px` }}>
      <MenuBar />
      <OptionsBar />
      <div className="ws-main">
        {!hidden && <Toolbar />}
        <Viewport />
        {!hidden && any && (
          <aside className="dock">
            <div className="dock-grip" onPointerDown={startDrag} />
            <LayersPanel />
            <MeasurementsPanel />
            <PropertiesPanel />
            <ProcessPanel />
          </aside>
        )}
      </div>
      <StatusBar />
    </div>
  );
}
