/** Live device state from the backend's WebSocket, plus the device UI state (selection, placing, timeline). */
import { create } from "zustand";
import { api } from "./api";
import { DEFAULT_FILTERS, type Filters } from "./logic";
import type { Device, Features, LiveEvent, NodeInfo, ServerMessage, SourceStatus, Timeline } from "./types";

export type Link = "off" | "connecting" | "live" | "offline" | "unpaired";

export interface Alert {
  key: number;
  device: Device;
  at: number;
}

export interface Placing {
  kind: "device" | "node";
  id: string;
}

interface LiveState {
  link: Link;
  devices: Record<string, Device>;
  nodes: Record<string, NodeInfo>;
  status: Record<string, SourceStatus>;
  features: Features | null;
  learning: boolean;
  events: LiveEvent[];
  alerts: Alert[];
  births: Record<string, number>; // device id -> when its "new" ring started (performance.now ms)

  selected: string | null;
  hovered: string | null;
  placing: Placing | null;
  dragging: string | null;
  filters: Filters;
  showNodes: boolean;

  timeline: { open: boolean; t: number | null; data: Timeline | null; loading: boolean; playing: boolean };

  setLink: (l: Link) => void;
  receive: (m: ServerMessage) => void;
  upsert: (d: Device) => void;
  select: (id: string | null) => void;
  hover: (id: string | null) => void;
  startPlacing: (p: Placing | null) => void;
  setDragging: (id: string | null) => void;
  setFilters: (f: Partial<Filters>) => void;
  dismissAlert: (key: number) => void;
  openTimeline: (open: boolean) => Promise<void>;
  scrub: (t: number | null) => void;
  setPlaying: (p: boolean) => void;
}

let alertKey = 0;
const MAX_EVENTS = 400;

export const useLive = create<LiveState>()((set) => ({
  link: "off",
  devices: {},
  nodes: {},
  status: {},
  features: null,
  learning: false,
  events: [],
  alerts: [],
  births: {},
  selected: null,
  hovered: null,
  placing: null,
  dragging: null,
  filters: DEFAULT_FILTERS,
  showNodes: true,
  timeline: { open: false, t: null, data: null, loading: false, playing: false },

  setLink: (l) => set({ link: l }),
  receive: (m) => {
    switch (m.t) {
      case "hello":
        set({
          devices: Object.fromEntries(m.devices.map((d) => [d.id, d])),
          nodes: Object.fromEntries(m.nodes.map((n) => [n.id, n])),
          status: m.status, features: m.features, learning: m.learning, link: "live",
        });
        break;
      case "devices":
        set((s) => {
          const devices = { ...s.devices };
          for (const d of m.devices) devices[d.id] = d;
          return { devices };
        });
        break;
      case "device-new":
        set((s) => ({
          devices: { ...s.devices, [m.device.id]: m.device },
          alerts: [...s.alerts.slice(-2), { key: ++alertKey, device: m.device, at: Date.now() }],
          births: { ...s.births, [m.device.id]: performance.now() },
        }));
        break;
      case "device-removed":
        set((s) => {
          const devices = { ...s.devices };
          delete devices[m.id];
          return { devices, selected: s.selected === m.id ? null : s.selected };
        });
        break;
      case "nodes":
        set({ nodes: Object.fromEntries(m.nodes.map((n) => [n.id, n])) });
        break;
      case "status":
        set({ status: m.status });
        break;
      case "event":
        set((s) => ({ events: [...s.events.slice(-MAX_EVENTS + 1), m.event] }));
        break;
    }
  },
  upsert: (d) => set((s) => ({ devices: { ...s.devices, [d.id]: d } })),
  select: (id) => set({ selected: id }),
  hover: (id) => set({ hovered: id }),
  startPlacing: (p) => set({ placing: p }),
  setDragging: (id) => set({ dragging: id }),
  setFilters: (f) => set((s) => ({ filters: { ...s.filters, ...f } })),
  dismissAlert: (key) => set((s) => ({ alerts: s.alerts.filter((a) => a.key !== key) })),
  openTimeline: async (open) => {
    if (!open) {
      set((s) => ({ timeline: { ...s.timeline, open: false, t: null, playing: false } }));
      return;
    }
    set((s) => ({ timeline: { ...s.timeline, open: true, loading: true } }));
    try {
      const data = await api.timeline(24);
      set((s) => ({ timeline: { ...s.timeline, data, loading: false } }));
    } catch {
      set((s) => ({ timeline: { ...s.timeline, loading: false } }));
    }
  },
  scrub: (t) => set((s) => ({ timeline: { ...s.timeline, t, playing: t === null ? false : s.timeline.playing } })),
  setPlaying: (p) => set((s) => ({ timeline: { ...s.timeline, playing: p } })),
}));

/** Connect the WebSocket and keep it connected. Returns a function that closes it for good. */
export function connectLive(): () => void {
  let ws: WebSocket | null = null;
  let stopped = false;
  let delay = 1000;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const open = () => {
    if (stopped) return;
    useLive.getState().setLink(useLive.getState().link === "live" ? "offline" : "connecting");
    const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/live`;
    ws = new WebSocket(url);
    ws.onmessage = (e) => {
      try {
        useLive.getState().receive(JSON.parse(e.data) as ServerMessage);
        delay = 1000;
      } catch {
        /* ignore a malformed frame */
      }
    };
    ws.onclose = () => {
      if (stopped) return;
      if (useLive.getState().link === "live") useLive.getState().setLink("offline");
      timer = setTimeout(open, delay);
      delay = Math.min(delay * 2, 15000);
    };
  };
  open();
  return () => {
    stopped = true;
    clearTimeout(timer);
    ws?.close();
  };
}
