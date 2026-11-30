/** App-level state: which screen, the open project, processing jobs, preferences. */
import { create } from "zustand";
import { api, type AppInfo, type JobInfo, type ProjectDetail, type ProjectSummary } from "../api";
import type { Units } from "../types";

export interface Prefs {
  units: Units;
  decimals: number | null; // null = the unit's default
  scanSigmaMm: number; // 1-sigma accuracy assumed for the LiDAR mesh
  showUncertainty: boolean;
  panels: { layers: boolean; measurements: boolean; properties: boolean; process: boolean };
  panelWidth: number;
  orbitAtCursor: boolean;
  invertWheel: boolean;
}

export const DEFAULT_PREFS: Prefs = {
  units: "m",
  decimals: null,
  scanSigmaMm: 4,
  showUncertainty: true,
  panels: { layers: true, measurements: true, properties: true, process: true },
  panelWidth: 300,
  orbitAtCursor: true,
  invertWheel: false,
};

export type Dialog = null | "new" | "calibrate" | "prefs" | "about" | "shortcuts" | "rename" | "guide";

interface Toast {
  id: number;
  text: string;
  kind: "info" | "error" | "ok";
}

interface AppState {
  info: AppInfo | null;
  prefs: Prefs;
  projects: ProjectSummary[];
  projectId: string | null;
  project: ProjectDetail | null;
  job: JobInfo | null;
  log: { n: number; text: string }[];
  dialog: Dialog;
  toasts: Toast[];
  error: string | null;

  boot: () => Promise<void>;
  refreshProjects: () => Promise<void>;
  openProject: (id: string) => Promise<void>;
  closeProject: () => void;
  refreshProject: () => Promise<void>;
  setPrefs: (p: Partial<Prefs>) => void;
  setDialog: (d: Dialog) => void;
  toast: (text: string, kind?: Toast["kind"]) => void;
  dismissToast: (id: number) => void;
  process: (steps?: string[]) => Promise<void>;
  cancelJob: () => Promise<void>;
}

let toastId = 0;
let prefsTimer: ReturnType<typeof setTimeout> | undefined;
let poller: ReturnType<typeof setInterval> | undefined;

export const useApp = create<AppState>()((set, get) => ({
  info: null,
  prefs: DEFAULT_PREFS,
  projects: [],
  projectId: null,
  project: null,
  job: null,
  log: [],
  dialog: null,
  toasts: [],
  error: null,

  boot: async () => {
    try {
      const [info, prefs, projects] = await Promise.all([api.info(), api.prefs(), api.projects()]);
      const merged = { ...DEFAULT_PREFS, ...(prefs as Partial<Prefs>) };
      merged.panels = { ...DEFAULT_PREFS.panels, ...((prefs as Partial<Prefs>).panels ?? {}) };
      set({ info, prefs: merged, projects, error: null });
      const last = new URLSearchParams(location.search).get("project");
      if (last && projects.some((p) => p.id === last)) await get().openProject(last);
    } catch (e) {
      set({ error: (e as Error).message });
    }
    if (!poller) poller = setInterval(() => void pollJob(), 700);
  },

  refreshProjects: async () => set({ projects: await api.projects() }),

  openProject: async (id) => {
    const project = await api.project(id);
    set({ projectId: id, project, job: project.job, log: [] });
    history.replaceState(null, "", `?project=${encodeURIComponent(id)}`);
    document.title = `${project.name} - Spectra`;
  },

  closeProject: () => {
    set({ projectId: null, project: null, job: null, log: [] });
    history.replaceState(null, "", location.pathname);
    document.title = "Spectra";
    void get().refreshProjects();
  },

  refreshProject: async () => {
    const id = get().projectId;
    if (!id) return;
    const project = await api.project(id);
    if (get().projectId === id) set({ project, job: project.job ?? get().job });
  },

  setPrefs: (p) => {
    set((s) => ({ prefs: { ...s.prefs, ...p } }));
    clearTimeout(prefsTimer);
    prefsTimer = setTimeout(() => void api.savePrefs(get().prefs as unknown as Record<string, unknown>).catch(() => undefined), 400);
  },

  setDialog: (d) => set({ dialog: d }),

  toast: (text, kind = "info") => {
    const id = ++toastId;
    set((s) => ({ toasts: [...s.toasts.slice(-3), { id, text, kind }] }));
    setTimeout(() => get().dismissToast(id), kind === "error" ? 8000 : 4000);
  },
  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),

  process: async (steps) => {
    const id = get().projectId;
    if (!id) return;
    try {
      const job = await api.process(id, steps);
      if ("id" in job) set({ job, log: [] });
      else get().toast("Nothing left to process.", "info");
    } catch (e) {
      get().toast((e as Error).message, "error");
    }
  },

  cancelJob: async () => {
    const job = get().job;
    if (job) await api.cancel(job.id).catch(() => undefined);
  },
}));

/** Follow the open project's job: progress, new log lines, and a refresh when it ends. */
async function pollJob() {
  const s = useApp.getState();
  if (!s.projectId) return;
  let job = s.job;
  if (!job || job.project !== s.projectId) return;
  const live = job.state === "queued" || job.state === "running";
  const last = s.log.length ? s.log[s.log.length - 1].n : 0;
  if (!live && last >= job.seq) return;
  try {
    job = await api.job(job.id, last);
  } catch {
    return;
  }
  const lines = job.lines ?? [];
  delete job.lines;
  const cur = useApp.getState();
  if (cur.projectId !== job.project) return;
  useApp.setState({ job, log: lines.length ? [...cur.log, ...lines].slice(-4000) : cur.log });
  if (live && job.state !== "queued" && job.state !== "running") {
    await cur.refreshProject();
    if (job.state === "done") cur.toast("Processing finished.", "ok");
    else if (job.state === "failed") cur.toast(`Processing failed: ${job.error ?? "see the log"}`, "error");
  } else if (live) {
    // A finished step can make the scene loadable (web/scene.json) mid-job.
    const step = job.steps[job.current]?.id;
    if (step && cur.project && !cur.project.steps.find((x) => x.id === step)?.done && job.progress >= 1) {
      void cur.refreshProject();
    }
  }
}
