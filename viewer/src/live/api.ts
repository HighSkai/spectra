/** REST calls to the Phase 3 backend. The pairing cookie rides along automatically (same origin). */
import type { Device, History, NodeInfo, Timeline } from "./types";

export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

async function call<T>(method: string, url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method,
    credentials: "same-origin",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const msg = (data && (data.detail || data.error)) || res.statusText || `HTTP ${res.status}`;
    throw new ApiError(res.status, typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data as T;
}

const dev = (id: string) => `/api/devices/${encodeURIComponent(id)}`;

export interface Session {
  backend: boolean;
  auth: boolean;
  paired: boolean;
}

/** Is there a Spectra backend, and is this browser paired with it? (The Vite dev plugin alone has neither.) */
export async function session(): Promise<Session> {
  try {
    const res = await fetch("/api/session", { credentials: "same-origin" });
    if (!res.ok) return { backend: false, auth: false, paired: false };
    const data = await res.json();
    return { backend: true, auth: !!data.auth, paired: !!data.paired };
  } catch {
    return { backend: false, auth: false, paired: false };
  }
}

export const api = {
  pair: (key: string) => call<{ ok: boolean }>("POST", "/api/pair", { key }),
  patchDevice: (id: string, patch: Partial<Pick<Device, "owner" | "hidden" | "notes" | "category" | "linkId">> & {
    name?: string | null;
  }) => call<Device>("PATCH", dev(id), patch),
  pin: (id: string, x: number, z: number, floor: number | null, y?: number) =>
    call<Device>("PUT", `${dev(id)}/pin`, { x, z, floor, y }),
  unpin: (id: string) => call<Device>("DELETE", `${dev(id)}/pin`),
  block: (id: string) => call<Device>("POST", `${dev(id)}/block`),
  unblock: (id: string) => call<Device>("DELETE", `${dev(id)}/block`),
  forget: (id: string) => call<void>("DELETE", dev(id)),
  history: (id: string, hours: number) => call<History>("GET", `${dev(id)}/history?hours=${hours}`),
  timeline: (hours: number) => call<Timeline>("GET", `/api/timeline?hours=${hours}`),
  patchNode: (id: string, patch: { name?: string; position?: { x: number; z: number; floor: number | null; y?: number } | null }) =>
    call<NodeInfo>("PATCH", `/api/nodes/${encodeURIComponent(id)}`, patch),
  forgetNode: (id: string) => call<void>("DELETE", `/api/nodes/${encodeURIComponent(id)}`),
};
