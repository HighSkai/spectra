/** Client for the local Spectra server (capture/src/spectra_capture/app/server.py). */
import type { MeasureDoc } from "./types";

export interface Step {
  id: string;
  title: string;
  done: boolean;
  blocked?: string;
}

export interface JobInfo {
  id: number;
  project: string;
  state: "queued" | "running" | "done" | "failed" | "cancelled";
  current: number;
  steps: { id: string; title: string }[];
  progress: number;
  message: string;
  error: string | null;
  created: number;
  finished: number | null;
  seq: number;
  lines?: { n: number; text: string }[];
}

export interface ProjectSummary {
  id: string;
  name: string;
  kind: "posed" | "mesh" | "mesh-video" | "demo";
  kindTitle: string;
  created: string | null;
  modified: string | null;
  ready: boolean;
  hasSplat: boolean;
  thumbnail: boolean;
  measurements: number;
  path: string;
}

export interface ProjectDetail extends ProjectSummary {
  steps: Step[];
  sources: Record<string, string | string[]>;
  job: JobInfo | null;
  capture?: {
    format: string;
    frames_total: number;
    frames_used: number;
    axes: string;
    points: number;
    notes: string[];
    registration: { method: string; fitness: number; rmse_m: number };
  };
  alignment?: { method: string; fitness?: number; rmse_m?: number; verdict?: string };
  mesh?: { triangles: number; units: string; source: string };
}

export interface AppInfo {
  version: string;
  projectsRoot: string;
  window: boolean;
  /** Installed with Spectra-win-Setup.exe (updates itself), rather than run from a source checkout. */
  installed: boolean;
  training: { ready: boolean; reason: string; home: string; defaultHome: string; canSetUp: boolean };
  tools: { ffmpeg: boolean; colmap: boolean };
}

export interface UpdateRelease {
  version: string;
  notes: string;
  size: number; // bytes to download (the delta when there is one)
  delta: boolean;
  url?: string;
}

export interface UpdateStatus {
  installed: boolean;
  current: string;
  state: "idle" | "checking" | "up-to-date" | "available" | "downloading" | "ready" | "error";
  latest: UpdateRelease | null;
  progress: number;
  error: string | null;
  checkedAt: number | null;
  auto: boolean;
  scheduled: boolean;
  /** How to update a source checkout (it can't update itself). */
  howTo: string | null;
}

export type DialogKind = "capture-folder" | "capture-zip" | "mesh" | "videos" | "save-csv" | "save-json" | "save-png" | "training-folder";

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: body !== undefined && !(body instanceof Blob) ? { "Content-Type": "application/json" } : undefined,
    body: body === undefined ? undefined : body instanceof Blob ? body : JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      msg = (await res.json()).error ?? msg;
    } catch {
      /* not JSON */
    }
    throw new Error(msg);
  }
  const type = res.headers.get("Content-Type") ?? "";
  return (type.includes("json") ? await res.json() : await res.text()) as T;
}

const P = (id: string) => `/api/projects/${encodeURIComponent(id)}`;

export const api = {
  info: () => call<AppInfo>("GET", "/api/info"),
  prefs: () => call<Record<string, unknown>>("GET", "/api/prefs"),
  savePrefs: (p: Record<string, unknown>) => call<{ ok: boolean }>("PUT", "/api/prefs", p),
  projects: () => call<ProjectSummary[]>("GET", "/api/projects"),
  project: (id: string) => call<ProjectDetail>("GET", P(id)),
  create: (body: { name: string; kind: string; capture?: string; mesh?: string; videos?: string[] }) =>
    call<{ project: ProjectDetail; job: JobInfo | null }>("POST", "/api/projects", body),
  rename: (id: string, name: string) => call<ProjectDetail>("PATCH", P(id), { name }),
  trash: (id: string) => call<{ ok: boolean; trash: string }>("DELETE", P(id)),
  process: (id: string, steps?: string[]) => call<JobInfo>("POST", `${P(id)}/process`, steps ? { steps } : {}),
  measurements: (id: string) => call<MeasureDoc>("GET", `${P(id)}/measurements`),
  saveMeasurements: (id: string, doc: MeasureDoc) => call<{ ok: boolean }>("PUT", `${P(id)}/measurements`, doc),
  thumbnail: (id: string, jpeg: Blob) => call<{ ok: boolean }>("PUT", `${P(id)}/thumbnail`, jpeg),
  /** Write a file the user chose in a native save dialog. */
  write: (path: string, data: Blob) => call<{ ok: boolean; path: string }>("POST", `/api/write?path=${encodeURIComponent(path)}`, data),
  reveal: (id: string) => call<{ ok: boolean }>("POST", `${P(id)}/reveal`, {}),
  jobs: () => call<JobInfo[]>("GET", "/api/jobs"),
  job: (id: number, since: number) => call<JobInfo>("GET", `/api/jobs/${id}?since=${since}`),
  cancel: (id: number) => call<{ ok: boolean }>("POST", `/api/jobs/${id}/cancel`, {}),
  updates: () => call<UpdateStatus>("GET", "/api/updates"),
  checkUpdates: () => call<UpdateStatus>("POST", "/api/updates/check", {}),
  downloadUpdate: () => call<UpdateStatus>("POST", "/api/updates/download", {}),
  /** Installs the downloaded update and reopens Spectra (the window closes). */
  restartToUpdate: () => call<UpdateStatus>("POST", "/api/updates/restart", {}),
  /** File > Exit: closes Spectra (the window asks first while processing runs). */
  quit: () => call<{ ok: boolean }>("POST", "/api/quit", {}),
  /** Opens a console window running the GPU training setup. */
  setupTraining: () => call<{ ok: boolean; home: string }>("POST", "/api/training/setup", {}),
  /** Native file dialog; throws if there is no Spectra window (browser mode). */
  dialog: (kind: DialogKind, name?: string) => call<{ paths: string[] }>("POST", "/api/dialog", { kind, name }),
};

export const projectBase = (id: string) => `/p/${encodeURIComponent(id)}/web/`;

/** Download text in browser mode (no native save dialog). */
export function download(name: string, data: Blob) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(data);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
