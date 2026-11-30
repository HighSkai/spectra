/** 3D view state: the loaded scene, layers, section box, navigation and camera requests. */
import { create } from "zustand";
import type { Collider } from "../lib/collision";
import type { MeasureMesh } from "../three/MeasureMesh";
import type { MeshStyle, NavMode, PickPoint, SceneManifest, SectionBox, Vec3 } from "../types";

export type ViewName = "top" | "front" | "back" | "left" | "right" | "iso" | "frame";

export interface ViewRequest {
  view: ViewName;
  target?: Vec3;
  radius?: number;
  nonce: number;
}

interface Layers {
  splat: boolean;
  mesh: boolean;
  meshStyle: MeshStyle;
  meshOpacity: number;
  measurements: boolean;
  grid: boolean;
  labels: boolean;
}

interface Load {
  mesh: number;
  measure: "idle" | "loading" | "ready" | "error";
  splat: number;
  splatState: "idle" | "loading" | "ready" | "error";
}

interface ViewState {
  manifest: SceneManifest | null;
  baseUrl: string;
  sceneError: string | null;
  load: Load;
  layers: Layers;
  section: SectionBox;
  nav: NavMode;
  pointerLocked: boolean;
  viewRequest: ViewRequest | null;
  measureMesh: MeasureMesh | null;
  collider: Collider | null;
  hover: PickPoint | null;
  fps: number;
  camera: { x: number; y: number; z: number; heading: number };

  reset: (manifest: SceneManifest | null, baseUrl: string) => void;
  setLoad: (p: Partial<Load>) => void;
  setLayers: (p: Partial<Layers>) => void;
  setSection: (p: Partial<SectionBox>) => void;
  resetSection: () => void;
  setNav: (n: NavMode) => void;
  requestView: (view: ViewName, target?: Vec3, radius?: number) => void;
}

let nonce = 0;

const fullBox = (m: SceneManifest | null): SectionBox => {
  const b = m?.bounds;
  if (!b) return { enabled: false, min: [-50, -5, -50], max: [50, 20, 50] };
  const pad = 0.05;
  return {
    enabled: false,
    min: [b.min[0] - pad, b.min[1] - pad, b.min[2] - pad],
    max: [b.max[0] + pad, b.max[1] + pad, b.max[2] + pad],
  };
};

export const useView = create<ViewState>()((set, get) => ({
  manifest: null,
  baseUrl: "",
  sceneError: null,
  load: { mesh: 0, measure: "idle", splat: 0, splatState: "idle" },
  layers: { splat: true, mesh: false, meshStyle: "shaded", meshOpacity: 1, measurements: true, grid: true, labels: true },
  section: fullBox(null),
  nav: "orbit",
  pointerLocked: false,
  viewRequest: null,
  measureMesh: null,
  collider: null,
  hover: null,
  fps: 0,
  camera: { x: 0, y: 0, z: 0, heading: 0 },

  reset: (manifest, baseUrl) => {
    const hasSplat = !!manifest?.assets.splats?.length;
    set({
      manifest,
      baseUrl,
      sceneError: null,
      load: { mesh: 0, measure: "idle", splat: 0, splatState: "idle" },
      layers: {
        splat: hasSplat,
        mesh: !hasSplat,
        meshStyle: "shaded",
        meshOpacity: 1,
        measurements: true,
        grid: true,
        labels: true,
      },
      section: fullBox(manifest),
      nav: "orbit",
      viewRequest: null,
      measureMesh: null,
      collider: null,
      hover: null,
    });
  },
  setLoad: (p) => set((s) => ({ load: { ...s.load, ...p } })),
  setLayers: (p) => set((s) => ({ layers: { ...s.layers, ...p } })),
  setSection: (p) => set((s) => ({ section: { ...s.section, ...p } })),
  resetSection: () => set((s) => ({ section: { ...fullBox(get().manifest), enabled: s.section.enabled } })),
  setNav: (n) => set({ nav: n }),
  requestView: (view, target, radius) => set({ viewRequest: { view, target, radius, nonce: ++nonce } }),
}));
