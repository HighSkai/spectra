/** The application menu bar (File, Edit, View, Measure, Process, Window, Help). */
import { useEffect, useRef, useState } from "react";
import { cmd, TOOLS } from "../commands";
import { useApp } from "../state/app";
import { useMeasure } from "../state/measure";
import { useView } from "../state/view";
import { Logo } from "./Icons";

interface Item {
  label?: string;
  shortcut?: string;
  action?: () => void;
  checked?: boolean;
  disabled?: boolean;
  separator?: boolean;
}

function useMenus(): { title: string; items: Item[] }[] {
  const project = useApp((s) => s.project);
  const job = useApp((s) => s.job);
  const panels = useApp((s) => s.prefs.panels);
  const tool = useMeasure((s) => s.tool);
  const snap = useMeasure((s) => s.snap);
  const axis = useMeasure((s) => s.axis);
  const selected = useMeasure((s) => s.selected);
  const canUndo = useMeasure((s) => s.past.length > 0 || !!s.draft);
  const canRedo = useMeasure((s) => s.future.length > 0);
  const cal = useMeasure((s) => s.doc.calibration);
  const layers = useView((s) => s.layers);
  const section = useView((s) => s.section.enabled);
  const nav = useView((s) => s.nav);
  const hasScene = useView((s) => !!s.manifest);
  const canSetUpTraining = useApp((s) => !!s.info?.training.canSetUp);
  const open = !!project;
  const busy = job?.state === "running" || job?.state === "queued";
  const S = { separator: true };
  return [
    {
      title: "File",
      items: [
        { label: "New Project…", shortcut: "Ctrl+N", action: cmd.newProject },
        { label: "Open…", shortcut: "Ctrl+O", action: cmd.home },
        { label: "Close Project", shortcut: "Ctrl+W", action: cmd.home, disabled: !open },
        S,
        { label: "Export Measurements as CSV…", shortcut: "Ctrl+E", action: () => void cmd.exportCsv(), disabled: !open },
        { label: "Export Measurements as JSON…", action: () => void cmd.exportJson(), disabled: !open },
        { label: "Save View as PNG…", shortcut: "Ctrl+Shift+S", action: () => void cmd.screenshot(), disabled: !hasScene },
        S,
        { label: "Show Project Folder", action: cmd.reveal, disabled: !open },
        S,
        { label: "Exit", shortcut: "Ctrl+Q", action: cmd.exit },
      ],
    },
    {
      title: "Edit",
      items: [
        { label: "Undo", shortcut: "Ctrl+Z", action: cmd.undo, disabled: !canUndo },
        { label: "Redo", shortcut: "Ctrl+Shift+Z", action: cmd.redo, disabled: !canRedo },
        S,
        { label: "Delete Measurement", shortcut: "Del", action: cmd.deleteSelected, disabled: !selected },
        S,
        { label: "Calibrate Scale…", shortcut: "Ctrl+K", action: cmd.calibrate, disabled: !open },
        { label: "Clear Calibration", action: cmd.clearCalibration, disabled: !cal },
        S,
        { label: "Preferences…", shortcut: "Ctrl+,", action: () => useApp.getState().setDialog("prefs") },
      ],
    },
    {
      title: "View",
      items: [
        { label: "Gaussian Splat", shortcut: "1", action: () => cmd.renderMode("splat"), checked: layers.splat && !layers.mesh, disabled: !hasScene },
        { label: "LiDAR Mesh", shortcut: "2", action: () => cmd.renderMode("mesh"), checked: layers.mesh && !layers.splat && layers.meshStyle === "shaded", disabled: !hasScene },
        { label: "Splat + Wireframe", shortcut: "3", action: () => cmd.renderMode("both"), checked: layers.splat && layers.mesh && layers.meshStyle === "wire", disabled: !hasScene },
        { label: "X-Ray", shortcut: "4", action: () => cmd.renderMode("xray"), checked: layers.mesh && layers.meshStyle === "xray", disabled: !hasScene },
        S,
        { label: "Top", shortcut: "Num 7", action: () => cmd.view("top"), disabled: !hasScene },
        { label: "Front", shortcut: "Num 1", action: () => cmd.view("front"), disabled: !hasScene },
        { label: "Right", shortcut: "Num 3", action: () => cmd.view("right"), disabled: !hasScene },
        { label: "Three-Quarter", shortcut: "Num 0", action: () => cmd.view("iso"), disabled: !hasScene },
        { label: "Frame All", shortcut: "F", action: () => cmd.view("frame"), disabled: !hasScene },
        { label: "Frame Selection", shortcut: "Shift+F", action: cmd.frameSelection, disabled: !selected },
        S,
        { label: "Walk Mode", shortcut: "W", action: cmd.toggleWalk, checked: nav === "walk", disabled: !hasScene },
        { label: "Section Box", shortcut: "S", action: cmd.toggleSection, checked: section, disabled: !hasScene },
        { label: "Grid", shortcut: "'", action: () => cmd.toggleLayer("grid"), checked: layers.grid },
        { label: "Measurements", action: () => cmd.toggleLayer("measurements"), checked: layers.measurements },
        { label: "Measurement Labels", action: () => cmd.toggleLayer("labels"), checked: layers.labels },
      ],
    },
    {
      title: "Measure",
      items: [
        ...TOOLS.map((t) => ({ label: t.label, shortcut: t.key, action: () => cmd.setTool(t.id), checked: tool === t.id, disabled: !hasScene })),
        S,
        { label: "Snap to Corners and Edges", action: () => useMeasure.getState().setSnap({ edge: !snap.edge }), checked: snap.edge },
        { label: "Snap to Fitted Surfaces", action: () => useMeasure.getState().setSnap({ plane: !snap.plane }), checked: snap.plane },
        { label: "Snap to Mesh Vertices", action: () => useMeasure.getState().setSnap({ vertex: !snap.vertex }), checked: snap.vertex },
        S,
        { label: "Lock to X Axis", shortcut: "X", action: () => useMeasure.getState().setAxis(axis === "x" ? "free" : "x"), checked: axis === "x" },
        { label: "Lock to Y Axis (vertical)", shortcut: "Y", action: () => useMeasure.getState().setAxis(axis === "y" ? "free" : "y"), checked: axis === "y" },
        { label: "Lock to Z Axis", shortcut: "Z", action: () => useMeasure.getState().setAxis(axis === "z" ? "free" : "z"), checked: axis === "z" },
      ],
    },
    {
      title: "Process",
      items: [
        { label: "Process Remaining Steps", action: () => cmd.process(), disabled: !open || busy },
        { label: "Train Gaussian Splat", action: () => cmd.process(["train", "align", "web"]), disabled: !open || busy || !project?.steps.some((s) => s.id === "train") },
        { label: "Rebuild Scene", action: () => cmd.process(["web"]), disabled: !open || busy },
        S,
        { label: "Cancel Processing", action: cmd.cancel, disabled: !busy },
        S,
        { label: "Set Up GPU Training…", action: () => void useApp.getState().setupTraining(), disabled: !canSetUpTraining },
      ],
    },
    {
      title: "Window",
      items: [
        { label: "Layers", action: () => cmd.togglePanel("layers"), checked: panels.layers },
        { label: "Measurements", action: () => cmd.togglePanel("measurements"), checked: panels.measurements },
        { label: "Properties", action: () => cmd.togglePanel("properties"), checked: panels.properties },
        { label: "Process", action: () => cmd.togglePanel("process"), checked: panels.process },
      ],
    },
    {
      title: "Help",
      items: [
        { label: "Capturing with an iPhone", action: () => useApp.getState().setDialog("guide") },
        { label: "Keyboard Shortcuts", shortcut: "Ctrl+/", action: () => useApp.getState().setDialog("shortcuts") },
        S,
        { label: "Check for Updates…", action: cmd.checkUpdates },
        { label: "About Spectra", action: () => useApp.getState().setDialog("about") },
      ],
    },
  ];
}

/** Right end of the menu bar: a downloaded update (restart to install), or one downloading. */
function UpdateBadge({ update }: { update: ReturnType<typeof useApp.getState>["update"] }) {
  if (!update?.latest) return null;
  const v = update.latest.version;
  if (update.state === "ready") {
    return <button className="update-badge ready" title={`Spectra ${v} is downloaded. Restart to install it, or it installs when you close Spectra.`}
                   onClick={() => useApp.getState().setDialog("updates")}>Restart to update</button>;
  }
  if (update.state === "downloading") {
    return <button className="update-badge" title={`Downloading Spectra ${v}`} onClick={() => useApp.getState().setDialog("updates")}>
      Updating… {Math.round(update.progress * 100)}%</button>;
  }
  if (update.state === "available") {
    return <button className="update-badge" title={`Spectra ${v} is available`} onClick={() => useApp.getState().setDialog("updates")}>Update available</button>;
  }
  return null;
}

export function MenuBar() {
  const menus = useMenus();
  const [open, setOpen] = useState<number | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const project = useApp((s) => s.project);
  const saving = useMeasure((s) => s.saving);
  const update = useApp((s) => s.update);

  useEffect(() => {
    if (open === null) return;
    const close = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(null);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(null);
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", esc);
    return () => {
      window.removeEventListener("mousedown", close);
      window.removeEventListener("keydown", esc);
    };
  }, [open]);

  return (
    <div className="menubar" ref={ref}>
      <div className="menubar-logo" title="Spectra"><Logo size={18} /></div>
      {menus.map((m, i) => (
        <div key={m.title} className="menu">
          <button className={`menu-title${open === i ? " open" : ""}`} onMouseDown={() => setOpen(open === i ? null : i)}
                  onMouseEnter={() => open !== null && setOpen(i)}>
            {m.title}
          </button>
          {open === i && (
            <div className="menu-pop" role="menu">
              {m.items.map((it, k) =>
                it.separator ? <div key={k} className="menu-sep" /> : (
                  <button key={k} className="menu-item" role="menuitem" disabled={it.disabled}
                          onClick={() => {
                            setOpen(null);
                            it.action?.();
                          }}>
                    <span className="menu-check">{it.checked ? "✓" : ""}</span>
                    <span className="menu-label">{it.label}</span>
                    <span className="menu-key">{it.shortcut}</span>
                  </button>
                ),
              )}
            </div>
          )}
        </div>
      ))}
      <div className="menubar-title">
        <UpdateBadge update={update} />
        {project ? (
          <>
            <span>{project.name}</span>
            <span className="menubar-save">{saving === "pending" ? "Saving…" : saving === "error" ? "Not saved" : saving === "saved" ? "Saved" : ""}</span>
          </>
        ) : "Spectra"}
      </div>
    </div>
  );
}
