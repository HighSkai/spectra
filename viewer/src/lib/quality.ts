import type { QualityLevel } from "../types";

export interface QualitySettings {
  label: string;
  dprScale: number; // fraction of the device pixel ratio
  maxDpr: number;
  splatTier: "low" | "high";
  bloom: boolean;
  smaa: boolean;
  maxStdDev: number; // Spark: how far out each Gaussian is drawn (lower = faster)
  edgeDistance: number; // m: edges fade out by this distance
}

export const QUALITY_LEVELS: QualityLevel[] = ["low", "medium", "high", "ultra"];

export const QUALITY: Record<QualityLevel, QualitySettings> = {
  low: { label: "Low", dprScale: 0.6, maxDpr: 1, splatTier: "low", bloom: false, smaa: false,
         maxStdDev: Math.sqrt(5), edgeDistance: 18 },
  medium: { label: "Medium", dprScale: 0.8, maxDpr: 1.25, splatTier: "low", bloom: true, smaa: false,
            maxStdDev: Math.sqrt(6), edgeDistance: 24 },
  high: { label: "High", dprScale: 1, maxDpr: 1.5, splatTier: "high", bloom: true, smaa: true,
          maxStdDev: Math.sqrt(8), edgeDistance: 30 },
  ultra: { label: "Ultra", dprScale: 1, maxDpr: 2, splatTier: "high", bloom: true, smaa: true,
           maxStdDev: Math.sqrt(8), edgeDistance: 40 },
};

export function dprFor(level: QualityLevel, deviceDpr: number): number {
  const q = QUALITY[level];
  return Math.max(0.5, Math.min(q.maxDpr, deviceDpr * q.dprScale));
}

export function stepQuality(level: QualityLevel, delta: -1 | 1): QualityLevel {
  const i = QUALITY_LEVELS.indexOf(level) + delta;
  return QUALITY_LEVELS[Math.max(0, Math.min(QUALITY_LEVELS.length - 1, i))];
}

export function isTouchDevice(): boolean {
  if (typeof window === "undefined") return false;
  return window.matchMedia?.("(pointer: coarse)").matches || navigator.maxTouchPoints > 1;
}

export function defaultQuality(): QualityLevel {
  return isTouchDevice() ? "low" : "high";
}
