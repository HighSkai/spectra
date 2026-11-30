import { useEffect } from "react";
import { cmd, TOOLS } from "./commands";
import { useApp } from "./state/app";
import { useMeasure } from "./state/measure";
import { useView } from "./state/view";
import { Dialogs } from "./ui/Dialogs";
import { Home } from "./ui/Home";
import { MenuBar } from "./ui/MenuBar";
import { Workspace } from "./ui/Workspace";

function typing(e: KeyboardEvent) {
  const t = e.target as HTMLElement | null;
  return !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
}

/** Global shortcuts (Photoshop-like where there is a Photoshop equivalent). */
function useShortcuts() {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (typing(e) || useApp.getState().dialog) return;
      const ctrl = e.ctrlKey || e.metaKey;
      const inProject = !!useApp.getState().projectId;
      const hasScene = !!useView.getState().manifest;
      const k = e.key.toLowerCase();
      const walking = useView.getState().nav === "walk" && useView.getState().pointerLocked;
      const handled = () => e.preventDefault();

      if (ctrl) {
        if (k === "n") return handled(), cmd.newProject();
        if (k === "q") return handled(), cmd.exit();
        if (k === "o") return handled(), cmd.home();
        if (k === "w" && inProject) return handled(), cmd.home();
        if (k === "z" && e.shiftKey) return handled(), cmd.redo();
        if (k === "z") return handled(), cmd.undo();
        if (k === "y") return handled(), cmd.redo();
        if (k === "e" && inProject) return handled(), void cmd.exportCsv();
        if (k === "s" && e.shiftKey && hasScene) return handled(), void cmd.screenshot();
        if (k === "k" && inProject) return handled(), cmd.calibrate();
        if (k === ",") return handled(), useApp.getState().setDialog("prefs");
        if (k === "/") return handled(), useApp.getState().setDialog("shortcuts");
        return;
      }
      if (!hasScene || e.altKey) return;
      if (e.key === "Escape") return cmd.escape();
      if (e.key === "Enter") return handled(), cmd.finish();
      if (e.key === "Backspace") return handled(), useMeasure.getState().undoPick();
      if (e.key === "Delete") return cmd.deleteSelected();
      if (walking && ["w", "a", "s", "d"].includes(k)) return; // movement keys while walking
      if (e.code === "Numpad7") return cmd.view("top");
      if (e.code === "Numpad1") return cmd.view("front");
      if (e.code === "Numpad3") return cmd.view("right");
      if (e.code === "Numpad0") return cmd.view("iso");
      if (k === "f") return e.shiftKey ? cmd.frameSelection() : cmd.view("frame");
      if (k === "1" && !e.code.startsWith("Numpad")) return cmd.renderMode("splat");
      if (k === "2" && !e.code.startsWith("Numpad")) return cmd.renderMode("mesh");
      if (k === "3" && !e.code.startsWith("Numpad")) return cmd.renderMode("both");
      if (k === "4" && !e.code.startsWith("Numpad")) return cmd.renderMode("xray");
      if (k === "w") return cmd.toggleWalk();
      if (k === "s") return cmd.toggleSection();
      if (k === "'") return cmd.toggleLayer("grid");
      if (k === "x" || k === "y" || k === "z") {
        const m = useMeasure.getState();
        return m.setAxis(m.axis === k ? "free" : k);
      }
      const tool = TOOLS.find((t) => t.key.toLowerCase() === k);
      if (tool) cmd.setTool(tool.id);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

function Toasts() {
  const toasts = useApp((s) => s.toasts);
  return (
    <div className="toasts" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`toast ${t.kind}`} onClick={() => useApp.getState().dismissToast(t.id)}>{t.text}</div>
      ))}
    </div>
  );
}

export function App() {
  const projectId = useApp((s) => s.projectId);
  useShortcuts();
  useEffect(() => {
    void useApp.getState().boot();
    // Dev-only handle on the stores for automated checks (the 3D bridge adds the renderer).
    if (import.meta.env.DEV) (window as unknown as Record<string, unknown>).__stores = { app: useApp, measure: useMeasure, view: useView };
  }, []);
  return (
    <>
      {projectId ? <Workspace /> : <div className="home-wrap"><MenuBar /><Home /></div>}
      <Dialogs />
      <Toasts />
    </>
  );
}
