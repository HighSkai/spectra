/** scene.json as written by `spectra-capture web` (Phase 1). World frame: Y-up, meters. */

export type Vec3 = [number, number, number];
export type Point2 = [number, number]; // [x, z] on the floor plane

export interface FloorInfo {
  id: number;
  name: string;
  elevation: number; // floor surface height
  ceiling: number; // typical ceiling height (absolute y)
  area: number;
}

export interface Room {
  id: string;
  name: string;
  floor: number;
  polygon: Point2[];
}

export interface SplatTier {
  id: "high" | "low" | string;
  url: string;
  count: number;
  shDegree: number;
  bytes: number;
  format: string;
}

export interface SceneManifest {
  spectra: number;
  name: string;
  generated: string;
  frame: { up: string; units: string; handedness: string; origin?: string };
  bounds: { min: Vec3; max: Vec3 } | null;
  floors: FloorInfo[];
  rooms: Room[];
  /** Compass offset: world heading (deg, clockwise from -Z) that points to true north. */
  northDeg?: number;
  assets: {
    mesh?: { url: string; triangles: number | null; bytes: number };
    collision?: { url: string; triangles: number; bytes: number };
    splats?: SplatTier[];
  };
  alignment: { method: string; fitness?: number; rmse_m?: number; verdict?: string } | null;
}

export type ViewMode = "mesh" | "splat";
export type NavMode = "walk" | "orbit";
export type QualityLevel = "low" | "medium" | "high" | "ultra";
