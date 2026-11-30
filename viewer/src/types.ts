/** Shared types. World frame everywhere: Y-up, right-handed, metres, ground floor at y = 0. */

export type Vec3 = [number, number, number];

export interface FloorInfo {
  id: number;
  name: string;
  elevation: number; // floor surface height
  ceiling: number; // typical ceiling height (absolute y)
  area: number;
}

export interface SplatTier {
  id: "high" | "low" | string;
  url: string;
  count: number;
  shDegree: number;
  bytes: number;
  format: string;
}

/** web/scene.json, written by `spectra-capture web`. Asset URLs are relative to web/. */
export interface SceneManifest {
  spectra: number;
  name: string;
  generated: string;
  frame: { up: string; units: string; handedness: string; origin?: string };
  bounds: { min: Vec3; max: Vec3 } | null;
  floors: FloorInfo[];
  assets: {
    mesh?: { url: string; triangles: number | null; bytes: number };
    collision?: { url: string; triangles: number; bytes: number };
    /** Full-resolution LiDAR mesh that measurements are taken on. */
    measure?: { url: string; triangles: number | null; bytes: number };
    splats?: SplatTier[];
  };
  alignment: { method: string; fitness?: number; rmse_m?: number; verdict?: string } | null;
}

export type RenderMode = "splat" | "mesh" | "both" | "xray";
export type MeshStyle = "shaded" | "wire" | "xray";
export type NavMode = "orbit" | "walk";
export type MeasureType = "distance" | "path" | "area" | "angle" | "height" | "planes" | "point";
export type Tool = "navigate" | MeasureType;
export type Units = "m" | "cm" | "mm" | "in" | "ft-in";
export type AxisLock = "free" | "x" | "y" | "z";

/** How a picked point was found. Ordered roughly from most to least precise. */
export type SnapKind = "corner" | "edge" | "vertex" | "plane" | "surface" | "axis";

export interface Plane {
  n: Vec3; // unit normal
  c: Vec3; // centroid of the fitted patch
  rms: number; // m, residual of the patch about the plane
  count: number; // triangles in the patch
  radius: number; // m, patch radius
}

export interface PickPoint {
  p: Vec3;
  n: Vec3;
  snap: SnapKind;
  /** 1-sigma uncertainty of this point (m), before scan accuracy is added. */
  sigma: number;
  plane?: Plane;
  /** Height tool: the surface straight below. */
  below?: Vec3;
  /** Set when the point was constrained to an axis through the previous point. */
  axis?: "x" | "y" | "z";
}

export interface Measurement {
  id: string;
  type: MeasureType;
  name: string;
  points: Vec3[];
  snaps: SnapKind[];
  sigmas: number[];
  planes?: Plane[];
  visible: boolean;
  note?: string;
  created: number;
  /** Cached display value (for CSV export and the start screen). */
  result?: { value: number; unit: string; text: string };
}

export interface Calibration {
  scale: number; // multiply LiDAR lengths by this
  referenceId: string;
  referenceName: string;
  known: number; // m, the true length entered
  measured: number; // m, LiDAR length of the reference
  date: string;
}

export interface MeasureDoc {
  version: 1;
  items: Measurement[];
  calibration: Calibration | null;
}

export interface SectionBox {
  enabled: boolean;
  min: Vec3;
  max: Vec3;
}
