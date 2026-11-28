import { create } from "zustand";
import type { Collider } from "../lib/collision";
import { defaultQuality, stepQuality } from "../lib/quality";
import type { FloorInfo, NavMode, Point2, QualityLevel, Room, SceneManifest, ViewMode } from "../types";

export type Panel = null | "settings" | "rooms" | "help" | "devices" | "device";

export interface Request {
  nonce: number;
}
export interface TeleportRequest extends Request {
  floor: number;
  x?: number;
  z?: number;
}
export interface FocusRequest extends Request {
  x: number;
  z: number;
  floor: number;
  radius: number;
}

interface LoadState {
  mesh: number; // 0..1
  splat: number;
  splatState: "idle" | "loading" | "ready" | "error";
}

export interface SpectraState {
  sceneName: string;
  baseUrl: string; // where the scene's files live, e.g. /scenes/demo/
  manifest: SceneManifest | null;
  error: string | null;
  load: LoadState;

  viewMode: ViewMode;
  navMode: NavMode;
  activeFloor: number;
  quality: QualityLevel;
  autoQuality: boolean;
  panel: Panel;
  pointerLocked: boolean;
  currentRoom: Room | null;
  hoveredRoom: string | null;

  collider: Collider | null;
  floorPlans: Record<number, Float32Array>;

  editor: { drawing: boolean; points: Point2[]; dirty: boolean; saving: boolean; message: string | null };
  teleport: TeleportRequest | null;
  focus: FocusRequest | null;

  setManifest: (m: SceneManifest) => void;
  setError: (e: string | null) => void;
  setLoad: (p: Partial<LoadState>) => void;
  setViewMode: (m: ViewMode) => void;
  toggleViewMode: () => void;
  setNavMode: (m: NavMode) => void;
  toggleNavMode: () => void;
  setActiveFloor: (id: number) => void;
  selectFloor: (id: number) => void;
  setQuality: (q: QualityLevel, auto?: boolean) => void;
  degradeQuality: () => void;
  setAutoQuality: (on: boolean) => void;
  setPanel: (p: Panel) => void;
  togglePanel: (p: Exclude<Panel, null>) => void;
  setPointerLocked: (v: boolean) => void;
  setCurrentRoom: (r: Room | null) => void;
  setHoveredRoom: (id: string | null) => void;
  setCollider: (c: Collider, plans: Record<number, Float32Array>) => void;
  requestTeleport: (floor: number, x?: number, z?: number) => void;
  requestFocus: (room: Room) => void;
  requestFocusAt: (x: number, z: number, floor: number, radius?: number) => void;

  startDrawing: () => void;
  addPoint: (p: Point2) => void;
  undoPoint: () => void;
  cancelDrawing: () => void;
  upsertRoom: (room: Room) => void;
  deleteRoom: (id: string) => void;
  renameFloor: (id: number, name: string) => void;
  setEditor: (p: Partial<SpectraState["editor"]>) => void;
}

let nonce = 0;

export function floorById(m: SceneManifest | null, id: number): FloorInfo | undefined {
  return m?.floors.find((f) => f.id === id);
}

export const useStore = create<SpectraState>()((set, get) => ({
  sceneName: "demo",
  baseUrl: "/scenes/demo/",
  manifest: null,
  error: null,
  load: { mesh: 0, splat: 0, splatState: "idle" },

  viewMode: "mesh",
  navMode: "orbit",
  activeFloor: 0,
  quality: defaultQuality(),
  autoQuality: true,
  panel: null,
  pointerLocked: false,
  currentRoom: null,
  hoveredRoom: null,

  collider: null,
  floorPlans: {},

  editor: { drawing: false, points: [], dirty: false, saving: false, message: null },
  teleport: null,
  focus: null,

  setManifest: (m) => set({ manifest: m, activeFloor: m.floors[0]?.id ?? 0 }),
  setError: (e) => set({ error: e }),
  setLoad: (p) => set((s) => ({ load: { ...s.load, ...p } })),
  setViewMode: (m) => set({ viewMode: m }),
  toggleViewMode: () => set((s) => ({ viewMode: s.viewMode === "mesh" ? "splat" : "mesh" })),
  setNavMode: (m) => set((s) => ({ navMode: m, editor: m === "walk" ? { ...s.editor, drawing: false, points: [] } : s.editor })),
  toggleNavMode: () => get().setNavMode(get().navMode === "walk" ? "orbit" : "walk"),
  setActiveFloor: (id) => set({ activeFloor: id }),
  selectFloor: (id) => {
    set({ activeFloor: id });
    if (get().navMode === "walk") get().requestTeleport(id);
  },
  setQuality: (q, auto = false) => set({ quality: q, autoQuality: auto }),
  degradeQuality: () => set((s) => ({ quality: stepQuality(s.quality, -1) })),
  setAutoQuality: (on) => set({ autoQuality: on }),
  setPanel: (p) => set({ panel: p }),
  togglePanel: (p) => set((s) => ({ panel: s.panel === p ? null : p })),
  setPointerLocked: (v) => set({ pointerLocked: v }),
  setCurrentRoom: (r) => {
    if (get().currentRoom?.id !== r?.id || get().currentRoom?.name !== r?.name) set({ currentRoom: r });
  },
  setHoveredRoom: (id) => set({ hoveredRoom: id }),
  setCollider: (c, plans) => set({ collider: c, floorPlans: plans }),
  requestTeleport: (floor, x, z) => set({ teleport: { floor, x, z, nonce: ++nonce } }),
  requestFocus: (room) => {
    const xs = room.polygon.map((p) => p[0]);
    const zs = room.polygon.map((p) => p[1]);
    const radius = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...zs) - Math.min(...zs)) / 2;
    set({
      activeFloor: room.floor,
      focus: {
        x: (Math.max(...xs) + Math.min(...xs)) / 2,
        z: (Math.max(...zs) + Math.min(...zs)) / 2,
        floor: room.floor,
        radius,
        nonce: ++nonce,
      },
    });
  },

  requestFocusAt: (x, z, floor, radius = 1.5) =>
    set({ activeFloor: floor, focus: { x, z, floor, radius, nonce: ++nonce } }),

  startDrawing: () => set((s) => ({ editor: { ...s.editor, drawing: true, points: [], message: null } })),
  addPoint: (p) => set((s) => ({ editor: { ...s.editor, points: [...s.editor.points, p] } })),
  undoPoint: () => set((s) => ({ editor: { ...s.editor, points: s.editor.points.slice(0, -1) } })),
  cancelDrawing: () => set((s) => ({ editor: { ...s.editor, drawing: false, points: [] } })),
  upsertRoom: (room) =>
    set((s) => {
      if (!s.manifest) return {};
      const rooms = s.manifest.rooms.some((r) => r.id === room.id)
        ? s.manifest.rooms.map((r) => (r.id === room.id ? room : r))
        : [...s.manifest.rooms, room];
      return { manifest: { ...s.manifest, rooms }, editor: { ...s.editor, dirty: true } };
    }),
  deleteRoom: (id) =>
    set((s) =>
      s.manifest
        ? {
            manifest: { ...s.manifest, rooms: s.manifest.rooms.filter((r) => r.id !== id) },
            editor: { ...s.editor, dirty: true },
          }
        : {},
    ),
  renameFloor: (id, name) =>
    set((s) =>
      s.manifest
        ? {
            manifest: { ...s.manifest, floors: s.manifest.floors.map((f) => (f.id === id ? { ...f, name } : f)) },
            editor: { ...s.editor, dirty: true },
          }
        : {},
    ),
  setEditor: (p) => set((s) => ({ editor: { ...s.editor, ...p } })),
}));
