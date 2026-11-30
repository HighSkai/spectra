/** Measurement exports: CSV for spreadsheets, JSON with everything (points, planes, calibration). */
import type { MeasureDoc, Units } from "../types";
import { compute, contextFor, TYPE_NAMES } from "./measure";
import { formatAngle, lengthIn, unitLabel } from "./units";

function cell(v: string | number): string {
  const s = String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function toCsv(doc: MeasureDoc, units: Units, scanSigma: number, project: string): string {
  const ctx = contextFor(doc.calibration, scanSigma);
  const u = unitLabel(units);
  const rows: (string | number)[][] = [
    ["Spectra measurements", project],
    ["Units", u, "Scale", doc.calibration ? `calibrated x${doc.calibration.scale.toFixed(5)} (${doc.calibration.referenceName})` : "LiDAR (not calibrated)"],
    [],
    ["Name", "Type", "Value", "Unit", "± (95%)", "Details", "Points (world frame, metres)", "Note"],
  ];
  for (const m of doc.items) {
    const r = compute(m, ctx);
    if (!r) continue;
    let value: number | string = "";
    let unit = "";
    let pm: number | string = "";
    if (r.kind === "length") {
      value = +lengthIn(r.value, units).toFixed(4);
      unit = u;
      pm = +lengthIn(2 * r.sigma, units).toFixed(4);
    } else if (r.kind === "area") {
      const f = lengthIn(1, units) ** 2;
      value = +(r.value * f).toFixed(4);
      unit = `${u}²`;
      pm = +(2 * r.sigma * f).toFixed(4);
    } else if (r.kind === "angle") {
      value = +r.value.toFixed(2);
      unit = "deg";
      pm = +(2 * r.sigma).toFixed(2);
    }
    const details = r.parts
      .map((p) => `${p.label}: ${p.kind === "angle" ? formatAngle(p.value) : p.kind === "point" ? p.value : `${lengthIn(p.value, units).toFixed(4)} ${u}`}`)
      .join("; ");
    const pts = m.points.map((p) => `(${p.map((c) => c.toFixed(4)).join(" ")})`).join(" ");
    rows.push([m.name, TYPE_NAMES[m.type], value, unit, pm, details, pts, m.note ?? ""]);
  }
  return rows.map((r) => r.map(cell).join(",")).join("\r\n") + "\r\n";
}

export function toJson(doc: MeasureDoc, project: string): string {
  return JSON.stringify({ spectra: "measurements", project, exported: new Date().toISOString(), ...doc }, null, 2);
}
