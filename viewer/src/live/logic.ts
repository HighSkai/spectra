/** Pure helpers for the device layer (unit-tested in tests/live.test.ts). */
import type { Device, TrackPoint } from "./types";

export const COLORS = { wifi: "#38E8FF", ble: "#A98BFF" } as const;

/** Where a device was at time t, interpolated from its timeline track. null if it wasn't being seen then. */
export function positionAt(track: TrackPoint[] | undefined, t: number, gap = 150): TrackPoint | null {
  if (!track?.length || t < track[0][0] - 5) return null;
  let lo = 0;
  let hi = track.length - 1;
  if (t >= track[hi][0]) return t - track[hi][0] <= gap ? track[hi] : null;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (track[mid][0] <= t) lo = mid;
    else hi = mid;
  }
  const a = track[lo];
  const b = track[hi];
  if (b[0] - a[0] > gap) return t - a[0] <= gap ? a : null; // a gap in the history: it was away
  const k = (t - a[0]) / Math.max(b[0] - a[0], 1e-6);
  if (a[4] !== b[4]) return k < 0.5 ? a : b; // floors don't interpolate
  return [t, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k, a[3] + (b[3] - a[3]) * k, a[4],
    k < 0.5 ? a[5] : b[5], a[6] + (b[6] - a[6]) * k, k < 0.5 ? a[7] : b[7]];
}

export interface Filters {
  query: string;
  kind: "all" | "wifi" | "ble";
  showUnidentified: boolean;
  showOutside: boolean;
  showHidden: boolean;
}

export const DEFAULT_FILTERS: Filters = { query: "", kind: "all", showUnidentified: true, showOutside: false,
  showHidden: false };

/** Devices that belong on the map and in the list with these filters. */
export function visible(d: Device, f: Filters): boolean {
  if (d.hidden && !f.showHidden) return false;
  if (f.kind !== "all" && d.kind !== f.kind) return false;
  if (!f.showOutside && d.position?.outside) return false;
  // Faint one-node fingerprints are mostly passers-by and neighbours.
  if (d.identity === "fingerprint" && (!f.showUnidentified || (d.position?.method === "near" && d.owner !== "mine"))) {
    return false;
  }
  if (f.query) {
    const q = f.query.toLowerCase();
    const hay = [d.name, d.vendor, d.ip, d.mac, d.model, d.position?.roomName, ...Object.values(d.names)]
      .filter(Boolean).join(" ").toLowerCase();
    if (!hay.includes(q)) return false;
  }
  return true;
}

/** Pulse frequency (Hz) from activity 0..1; idle devices barely breathe. */
export function pulseHz(d: Pick<Device, "activity" | "online">): number {
  if (!d.online) return 0;
  return 0.25 + 1.75 * Math.min(Math.max(d.activity, 0), 1);
}

/** 0..1 ring size from RSSI (-100 dBm -> 0, -40 dBm -> 1). Wi-Fi without RSSI uses its activity instead. */
export function signalStrength(d: Pick<Device, "rssi" | "activity" | "kind">): number {
  if (d.rssi == null) return 0.25 + 0.5 * Math.min(d.activity, 1);
  return Math.min(Math.max((d.rssi + 100) / 60, 0), 1);
}

/** How bright a marker is: dims when idle, dimmer still when offline. */
export function markerAlpha(d: Pick<Device, "online" | "activity">): number {
  if (!d.online) return 0.22;
  return d.activity < 0.05 ? 0.55 : 1;
}

/** A spot on a ring around a room's centre, so devices placed there neither stack nor hide under the room label. */
export function spread(id: string, index: number, total: number, radius = 0.9): [number, number] {
  let h = 0;
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) | 0;
  const a = (index / Math.max(total, 1)) * Math.PI * 2 + Math.PI / 4 + (Math.abs(h) % 100) * 0.001;
  return [Math.cos(a) * radius, Math.sin(a) * radius];
}

export const METHOD_LABEL: Record<string, string> = {
  trilateration: "trilaterated", room: "room level", near: "near a node", pin: "pinned", linked: "follows linked device",
  node: "ESPresense node", hint: "room from its name",
};

export function ago(ts: number, now = Date.now() / 1000): string {
  const s = Math.max(0, now - ts);
  if (s < 10) return "now";
  if (s < 60) return `${Math.round(s)} s ago`;
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}
