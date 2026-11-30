/** Every user action in one place, so menus, the toolbar and shortcuts behave the same. */
import { api, download } from "./api";
import { toCsv, toJson } from "./lib/export";
import { useApp } from "./state/app";
import { useMeasure } from "./state/measure";
import { useView, type ViewName } from "./state/view";
import type { MeshStyle, Tool } from "./types";

export const TOOLS: { id: Tool; label: string; key: string; hint: string }[] = [
  { id: "navigate", label: "Navigate", key: "V", hint: "Drag to orbit, right-drag to pan, wheel to zoom. Click a label to select it." },
  { id: "distance", label: "Distance", key: "M", hint: "Click two points. Shift or X/Y/Z: lock to an axis." },
  { id: "path", label: "Path", key: "L", hint: "Click points along a path. Enter or double-click to finish." },
  { id: "area", label: "Area", key: "A", hint: "Click the corners. Click the first point, press Enter or double-click to close." },
  { id: "angle", label: "Angle", key: "G", hint: "Click three points: one end, the corner, the other end." },
  { id: "height", label: "Height", key: "H", hint: "Click a point to measure straight down to the surface below." },
  { id: "planes", label: "Wall to wall", key: "B", hint: "Click two flat surfaces (walls, floor and ceiling). The most precise tool for room sizes." },
  { id: "point", label: "Point", key: "I", hint: "Click to place a coordinate marker." },
];

async function saveText(kind: "save-csv" | "save-json", name: string, text: string, type: string) {
  const app = useApp.getState();
  const blob = new Blob([text], { type });
  if (app.info?.window) {
    const { paths } = await api.dialog(kind, name);
    if (!paths[0]) return;
    await api.write(paths[0], blob);
    app.toast(`Saved ${paths[0]}`, "ok");
  } else download(name, blob);
}

function safeName(s: string) {
  return s.replace(/[\\/:*?"<>|]+/g, "_").trim() || "spectra";
}

export const cmd = {
  newProject: () => useApp.getState().setDialog("new"),
  exit: () => {
    const s = useApp.getState();
    const busy = s.job?.state === "running" || s.job?.state === "queued";
    // the native window asks itself while processing runs; a browser tab can't, so ask here
    if (busy && !s.info?.window && !window.confirm("Processing is still running. Quitting stops it; you can resume it later. Quit?")) return;
    void api.quit().catch((e) => s.toast((e as Error).message, "error"));
  },
  checkUpdates: () => {
    useApp.getState().setDialog("updates");
    const s = useApp.getState().update?.state;
    if (s !== "downloading" && s !== "ready") void useApp.getState().checkUpdates();
  },
  home: () => {
    useMeasure.getState().clear();
    useApp.getState().closeProject();
  },
  open: (id: string) => void useApp.getState().openProject(id),
  setTool: (t: Tool) => {
    useMeasure.getState().setTool(t);
    if (t !== "navigate" && !useView.getState().measureMesh) {
      useApp.getState().toast("The LiDAR mesh is still loading; measuring starts when it's ready.", "info");
    }
  },
  undo: () => {
    const m = useMeasure.getState();
    if (m.draft) m.undoPick();
    else m.undo();
  },
  redo: () => useMeasure.getState().redo(),
  deleteSelected: () => {
    const m = useMeasure.getState();
    if (m.selected) m.remove(m.selected);
  },
  escape: () => {
    const m = useMeasure.getState();
    const app = useApp.getState();
    if (app.dialog) app.setDialog(null);
    else if (m.draft) m.cancelDraft();
    else if (m.tool !== "navigate") m.setTool("navigate");
    else if (m.selected) m.select(null);
  },
  finish: () => useMeasure.getState().finishDraft(),
  view: (v: ViewName) => {
    if (useView.getState().nav === "walk") useView.getState().setNav("orbit");
    useView.getState().requestView(v);
  },
  frameSelection: () => {
    const m = useMeasure.getState();
    const item = m.doc.items.find((i) => i.id === m.selected);
    if (!item || !item.points.length) return cmd.view("frame");
    const xs = item.points.map((p) => p[0]);
    const ys = item.points.map((p) => p[1]);
    const zs = item.points.map((p) => p[2]);
    const c: [number, number, number] = [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2, (Math.min(...zs) + Math.max(...zs)) / 2];
    const r = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), Math.max(...zs) - Math.min(...zs), 0.5) / 2;
    useView.getState().setNav("orbit");
    useView.getState().requestView("frame", c, r);
  },
  toggleWalk: () => {
    const v = useView.getState();
    if (v.nav === "walk") v.setNav("orbit");
    else if (v.collider) v.setNav("walk");
    else useApp.getState().toast("Walk mode needs the collision mesh (rebuild the scene).", "info");
  },
  renderMode: (mode: "splat" | "mesh" | "both" | "xray") => {
    const v = useView.getState();
    const hasSplat = !!v.manifest?.assets.splats?.length;
    if (mode === "splat" && !hasSplat) {
      useApp.getState().toast("This project has no trained splat yet.", "info");
      return;
    }
    const style: MeshStyle = mode === "xray" ? "xray" : mode === "both" ? "wire" : "shaded";
    v.setLayers({ splat: hasSplat && mode !== "mesh", mesh: mode !== "splat", meshStyle: style });
  },
  toggleLayer: (k: "grid" | "measurements" | "labels" | "splat" | "mesh") => {
    const v = useView.getState();
    v.setLayers({ [k]: !v.layers[k] });
  },
  toggleSection: () => {
    const v = useView.getState();
    v.setSection({ enabled: !v.section.enabled });
  },
  exportCsv: async () => {
    const app = useApp.getState();
    const doc = useMeasure.getState().doc;
    if (!app.project) return;
    if (!doc.items.length) return app.toast("There are no measurements to export yet.", "info");
    const csv = toCsv(doc, app.prefs.units, app.prefs.scanSigmaMm / 1000, app.project.name);
    await saveText("save-csv", `${safeName(app.project.name)} measurements.csv`, csv, "text/csv").catch((e) => app.toast(e.message, "error"));
  },
  exportJson: async () => {
    const app = useApp.getState();
    if (!app.project) return;
    const json = toJson(useMeasure.getState().doc, app.project.name);
    await saveText("save-json", `${safeName(app.project.name)} measurements.json`, json, "application/json").catch((e) => app.toast(e.message, "error"));
  },
  screenshot: async () => {
    const app = useApp.getState();
    const canvas = document.querySelector<HTMLCanvasElement>(".viewport canvas");
    if (!canvas || !app.project) return;
    const blob = await new Promise<Blob | null>((r) => canvas.toBlob(r, "image/png"));
    if (!blob) return;
    const name = `${safeName(app.project.name)}.png`;
    try {
      if (app.info?.window) {
        const { paths } = await api.dialog("save-png", name);
        if (!paths[0]) return;
        await api.write(paths[0], blob);
        app.toast(`Saved ${paths[0]}`, "ok");
      } else download(name, blob);
    } catch (e) {
      app.toast((e as Error).message, "error");
    }
  },
  reveal: () => {
    const id = useApp.getState().projectId;
    if (id) void api.reveal(id).catch((e) => useApp.getState().toast(e.message, "error"));
  },
  calibrate: () => {
    const m = useMeasure.getState();
    const sel = m.doc.items.find((i) => i.id === m.selected);
    if (!sel || !["distance", "planes", "height"].includes(sel.type)) {
      const any = m.doc.items.some((i) => ["distance", "planes", "height"].includes(i.type));
      useApp.getState().toast(any ? "Select a distance (or wall-to-wall) measurement of something you know the length of, then calibrate."
        : "First measure something you know the length of (a door, a tile, a tape), then calibrate.", "info");
      return;
    }
    useApp.getState().setDialog("calibrate");
  },
  clearCalibration: () => useMeasure.getState().setCalibration(null),
  togglePanel: (k: "layers" | "measurements" | "properties" | "process") => {
    const app = useApp.getState();
    app.setPrefs({ panels: { ...app.prefs.panels, [k]: !app.prefs.panels[k] } });
  },
  process: (steps?: string[]) => void useApp.getState().process(steps),
  cancel: () => void useApp.getState().cancelJob(),
};
