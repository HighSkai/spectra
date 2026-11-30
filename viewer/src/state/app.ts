/** App-level state: which screen, the open project, processing jobs, preferences. */
import { create } from "zustand";
import { api, type AppInfo, type JobInfo, type ProjectDetail, type ProjectSummary, type UpdateStatus } from "../api";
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
  /** Check for, and download, updates in the background (installed app). */
  updates: { auto: boolean };
  /** Training environment folder; null = the default for this copy of Spectra. */
  trainingHome: string | null;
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
  updates: { auto: true },
  trainingHome: null,
};

export type Dialog = null | "new" | "calibrate" | "prefs" | "about" | "shortcuts" | "rename" | "guide" | "updates";

interface Toast {
  id: number;
  text: string;
  kind: "info" | "error" | "ok";
}

interface AppState {
  info: AppInfo | null;
  update: UpdateStatus | null;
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
  refreshInfo: () => Promise<void>;
  checkUpdates: () => Promise<void>;
  downloadUpdate: () => Promise<void>;
  restartToUpdate: () => Promise<void>;
  setupTraining: () => Promise<void>;
}

let toastId = 0;
let prefsTimer: ReturnType<typeof setTimeout> | undefined;
let poller: ReturnType<typeof setInterval> | undefined;
let updateTimer: ReturnType<typeof setTimeout> | undefined;

export const useApp = create<AppState>()((set, get) => ({
  info: null,
  update: null,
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
      merged.updates = { ...DEFAULT_PREFS.updates, ...((prefs as Partial<Prefs>).updates ?? {}) };
      set({ info, prefs: merged, projects, error: null });
      const last = new URLSearchParams(location.search).get("project");
      if (last && projects.some((p) => p.id === last)) await get().openProject(last);
    } catch (e) {
      set({ error: (e as Error).message });
    }
    if (!poller) poller = setInterval(() => void pollJob(), 700);
    if (!updateTimer) void pollUpdate();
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

  refreshInfo: async () => {
    const info = await api.info().catch(() => null);
    if (info) set({ info });
  },

  checkUpdates: async () => {
    try {
      set({ update: await api.checkUpdates() });
      schedulePoll(400);
    } catch (e) {
      get().toast((e as Error).message, "error");
    }
  },

  downloadUpdate: async () => {
    try {
      set({ update: await api.downloadUpdate() });
      schedulePoll(400);
    } catch (e) {
      get().toast((e as Error).message, "error");
    }
  },

  restartToUpdate: async () => {
    try {
      set({ update: await api.restartToUpdate() });
      get().toast("Installing the update. Spectra reopens in a moment.", "ok");
    } catch (e) {
      get().toast((e as Error).message, "error");
    }
  },

  setupTraining: async () => {
    try {
      const { home } = await api.setupTraining();
      get().toast(`The training setup is running in its own window (installing into ${home}). It downloads about 3 GB.`, "info");
    } catch (e) {
      get().toast((e as Error).message, "error");
    }
  },
}));

function schedulePoll(ms: number) {
  clearTimeout(updateTimer);
  updateTimer = setTimeout(() => void pollUpdate(), ms);
}

/** Follow the updater: quickly while it checks or downloads, every half minute otherwise. */
async function pollUpdate() {
  const prev = useApp.getState().update;
  let next: UpdateStatus | null = prev;
  try {
    next = await api.updates();
    useApp.setState({ update: next });
  } catch {
    /* no updater (an old server) or the app is closing */
  }
  if (prev && next && prev.state !== "ready" && next.state === "ready" && next.latest) {
    useApp.getState().toast(`Spectra ${next.latest.version} is ready: restart to update (or it installs when you close Spectra).`, "ok");
  }
  if (useApp.getState().info && !useApp.getState().info!.training.ready) void useApp.getState().refreshInfo();
  const live = next?.state === "checking" || next?.state === "downloading";
  schedulePoll(live ? 700 : 30_000);
}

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
