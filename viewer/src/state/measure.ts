/** Measurements: the saved document, the active tool and its draft, selection, undo/redo, autosave. */
import { create } from "zustand";
import { api } from "../api";
import { minPoints, nextName } from "../lib/measure";
import type { AxisLock, Calibration, MeasureDoc, Measurement, MeasureType, PickPoint, Plane, Tool, Vec3 } from "../types";

export interface SnapSettings {
  vertex: boolean;
  edge: boolean; // edges and corners found by intersecting fitted planes
  plane: boolean; // project picks onto the locally fitted surface
}

interface Draft {
  type: MeasureType;
  points: PickPoint[];
}

interface MeasureState {
  projectId: string | null;
  doc: MeasureDoc;
  selected: string | null;
  tool: Tool;
  draft: Draft | null;
  snap: SnapSettings;
  axis: AxisLock;
  past: MeasureDoc[];
  future: MeasureDoc[];
  saving: "idle" | "pending" | "saved" | "error";

  load: (projectId: string) => Promise<void>;
  clear: () => void;
  setTool: (t: Tool) => void;
  setSnap: (p: Partial<SnapSettings>) => void;
  setAxis: (a: AxisLock) => void;
  addPick: (p: PickPoint) => void;
  undoPick: () => void;
  finishDraft: () => void;
  cancelDraft: () => void;
  select: (id: string | null) => void;
  update: (id: string, patch: Partial<Measurement>) => void;
  remove: (id: string) => void;
  removeAll: () => void;
  setCalibration: (c: Calibration | null) => void;
  undo: () => void;
  redo: () => void;
}

const EMPTY: MeasureDoc = { version: 1, items: [], calibration: null };
let saveTimer: ReturnType<typeof setTimeout> | undefined;

function uid() {
  return Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
}

/** Points a tool takes before it completes by itself (null: open-ended, finish with Enter). */
export function autoFinishAt(type: MeasureType): number | null {
  return { distance: 2, path: null, area: null, angle: 3, height: 2, planes: 2, point: 1 }[type];
}

export const useMeasure = create<MeasureState>()((set, get) => {
  /** Apply a change to the document, recording it for undo and scheduling a save. */
  const commit = (doc: MeasureDoc) => {
    set((s) => ({ doc, past: [...s.past.slice(-99), s.doc], future: [], saving: "pending" }));
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => void save(), 500);
  };
  const save = async () => {
    const { projectId, doc } = get();
    if (!projectId) return;
    try {
      await api.saveMeasurements(projectId, doc);
      if (get().doc === doc) set({ saving: "saved" });
    } catch {
      set({ saving: "error" });
    }
  };

  return {
    projectId: null,
    doc: EMPTY,
    selected: null,
    tool: "navigate",
    draft: null,
    snap: { vertex: false, edge: true, plane: true },
    axis: "free",
    past: [],
    future: [],
    saving: "idle",

    load: async (projectId) => {
      set({ projectId, doc: EMPTY, selected: null, draft: null, past: [], future: [], saving: "idle" });
      try {
        const doc = await api.measurements(projectId);
        if (get().projectId !== projectId) return;
        set({
          doc: {
            version: 1,
            items: (doc.items ?? []).map((m) => ({ ...m, snaps: m.snaps ?? [], sigmas: m.sigmas ?? [], visible: m.visible ?? true })),
            calibration: doc.calibration ?? null,
          },
          saving: "saved",
        });
      } catch {
        /* no file yet */
      }
    },
    clear: () => {
      clearTimeout(saveTimer);
      set({ projectId: null, doc: EMPTY, selected: null, draft: null, past: [], future: [], saving: "idle" });
    },

    setTool: (t) => set({ tool: t, draft: null }),
    setSnap: (p) => set((s) => ({ snap: { ...s.snap, ...p } })),
    setAxis: (a) => set({ axis: a }),

    addPick: (p) => {
      const { tool } = get();
      if (tool === "navigate") return;
      const draft = get().draft ?? { type: tool, points: [] };
      const points = [...draft.points, p];
      set({ draft: { ...draft, points } });
      const at = autoFinishAt(draft.type);
      if (at !== null && points.length >= at) get().finishDraft();
    },
    undoPick: () => {
      const d = get().draft;
      if (!d) return;
      set({ draft: d.points.length > 1 ? { ...d, points: d.points.slice(0, -1) } : null });
    },
    finishDraft: () => {
      const d = get().draft;
      if (!d) return;
      if (d.points.length < minPoints(d.type)) {
        set({ draft: null });
        return;
      }
      // A double-click to finish also lands two clicks on the same spot: drop the repeat.
      const pts = d.points.filter((p, i) => i === 0 || Math.hypot(p.p[0] - d.points[i - 1].p[0],
        p.p[1] - d.points[i - 1].p[1], p.p[2] - d.points[i - 1].p[2]) > 1e-4);
      if (pts.length < minPoints(d.type)) {
        set({ draft: null });
        return;
      }
      d.points = pts;
      const doc = get().doc;
      const planes: Plane[] | undefined = d.type === "planes" ? d.points.map((p) => p.plane!).filter(Boolean) : undefined;
      const item: Measurement = {
        id: uid(),
        type: d.type,
        name: nextName(doc.items, d.type),
        points: d.points.map((p) => p.p as Vec3),
        snaps: d.points.map((p) => p.snap),
        sigmas: d.points.map((p) => p.sigma),
        planes,
        visible: true,
        created: Date.now(),
      };
      commit({ ...doc, items: [...doc.items, item] });
      set({ draft: null, selected: item.id });
    },
    cancelDraft: () => set({ draft: null }),

    select: (id) => set({ selected: id }),
    update: (id, patch) => {
      const doc = get().doc;
      commit({ ...doc, items: doc.items.map((m) => (m.id === id ? { ...m, ...patch } : m)) });
    },
    remove: (id) => {
      const doc = get().doc;
      const calibration = doc.calibration?.referenceId === id ? null : doc.calibration;
      commit({ ...doc, calibration, items: doc.items.filter((m) => m.id !== id) });
      if (get().selected === id) set({ selected: null });
    },
    removeAll: () => commit({ ...get().doc, items: [], calibration: null }),
    setCalibration: (c) => commit({ ...get().doc, calibration: c }),

    undo: () => {
      const { past, doc, future } = get();
      if (!past.length) return;
      set({ doc: past[past.length - 1], past: past.slice(0, -1), future: [doc, ...future], saving: "pending" });
      clearTimeout(saveTimer);
      saveTimer = setTimeout(() => void save(), 500);
    },
    redo: () => {
      const { past, doc, future } = get();
      if (!future.length) return;
      set({ doc: future[0], future: future.slice(1), past: [...past, doc], saving: "pending" });
      clearTimeout(saveTimer);
      saveTimer = setTimeout(() => void save(), 500);
    },
  };
});
