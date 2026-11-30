/** Length, area and angle formatting and parsing. Values in are always SI (m, m², degrees). */
import type { Units } from "../types";

export const UNIT_OPTIONS: { id: Units; label: string }[] = [
  { id: "mm", label: "Millimetres" },
  { id: "cm", label: "Centimetres" },
  { id: "m", label: "Metres" },
  { id: "in", label: "Inches" },
  { id: "ft-in", label: "Feet and inches" },
];

const PER_M: Record<Exclude<Units, "ft-in">, number> = { m: 1, cm: 100, mm: 1000, in: 1 / 0.0254 };
const DEFAULT_DECIMALS: Record<Units, number> = { m: 3, cm: 1, mm: 0, in: 2, "ft-in": 0 };
const INCH = 0.0254;

export function decimalsFor(units: Units, override?: number | null): number {
  return override ?? DEFAULT_DECIMALS[units];
}

function fixed(v: number, d: number): string {
  const s = v.toFixed(d);
  return s === "-0" || /^-0\.0*$/.test(s) ? s.slice(1) : s;
}

/** Nearest 1/16 inch as a reduced fraction: 3.5 -> "3 1/2". */
export function inchFraction(inches: number, denom = 16): string {
  const neg = inches < 0;
  let whole = Math.floor(Math.abs(inches));
  let num = Math.round((Math.abs(inches) - whole) * denom);
  if (num === denom) {
    whole += 1;
    num = 0;
  }
  let den = denom;
  while (num > 0 && num % 2 === 0) {
    num /= 2;
    den /= 2;
  }
  const s = num ? (whole ? `${whole} ${num}/${den}` : `${num}/${den}`) : `${whole}`;
  return neg ? `-${s}` : s;
}

export function formatLength(m: number, units: Units, decimals?: number | null): string {
  if (!Number.isFinite(m)) return "-";
  if (units === "ft-in") {
    const neg = m < 0;
    const total = Math.abs(m) / INCH;
    let ft = Math.floor(total / 12);
    let inch = total - ft * 12;
    let frac = inchFraction(inch);
    if (frac.startsWith("12")) {
      ft += 1;
      inch = 0;
      frac = "0";
    }
    return `${neg ? "-" : ""}${ft ? `${ft}′ ` : ""}${frac}″`;
  }
  return `${fixed(m * PER_M[units], decimalsFor(units, decimals))} ${units}`;
}

/** Small lengths (uncertainties, offsets) in the most readable unit of the same system. */
export function formatSmall(m: number, units: Units): string {
  if (units === "in" || units === "ft-in") {
    const inch = m / INCH;
    return inch < 1 ? `${inchFraction(inch, 32)}″` : `${fixed(inch, 2)}″`;
  }
  return m < 0.01 ? `${fixed(m * 1000, 1)} mm` : m < 1 ? `${fixed(m * 1000, 0)} mm` : formatLength(m, units);
}

export function formatArea(m2: number, units: Units, decimals?: number | null): string {
  if (!Number.isFinite(m2)) return "-";
  if (units === "in") return `${fixed(m2 / (INCH * INCH), decimalsFor(units, decimals))} in²`;
  if (units === "ft-in") return `${fixed(m2 / (0.3048 * 0.3048), 2)} ft²`;
  if (units === "mm") return `${fixed(m2 * 1e6, 0)} mm²`;
  if (units === "cm") return `${fixed(m2 * 1e4, 1)} cm²`;
  return `${fixed(m2, Math.max(2, decimalsFor(units, decimals) - 1))} m²`;
}

export function formatAngle(deg: number): string {
  return Number.isFinite(deg) ? `${fixed(deg, 1)}°` : "-";
}

export function unitLabel(units: Units): string {
  return units === "ft-in" ? "ft" : units;
}

/** Value in display units (CSV export): ft-in becomes decimal feet. */
export function lengthIn(m: number, units: Units): number {
  return units === "ft-in" ? m / 0.3048 : m * PER_M[units];
}

/**
 * Parse a typed length. Accepts a bare number in `fallback` units, or with units:
 * "2.41 m", "241cm", "2410 mm", "95.5 in", "95.5\"", "7' 11 1/2\"", "7 ft 11.5 in".
 */
export function parseLength(text: string, fallback: Units): number | null {
  const t = text.trim().toLowerCase().replace(/[′’]/g, "'").replace(/[″”]/g, '"').replace(/,/g, ".");
  if (!t) return null;
  const num = (s: string): number | null => {
    s = s.trim();
    const mixed = s.match(/^(\d+(?:\.\d+)?)?\s*(?:(\d+)\s*\/\s*(\d+))?$/);
    if (!mixed || (!mixed[1] && !mixed[2])) return null;
    const whole = mixed[1] ? parseFloat(mixed[1]) : 0;
    const frac = mixed[2] ? parseInt(mixed[2], 10) / parseInt(mixed[3], 10) : 0;
    return Number.isFinite(frac) ? whole + frac : null;
  };
  const ftIn = t.match(/^(\d+(?:\.\d+)?)\s*(?:'|ft|feet)\s*(?:(.+?)\s*(?:"|in|inch|inches)?)?$/);
  if (ftIn) {
    const ft = parseFloat(ftIn[1]);
    const inch = ftIn[2] ? num(ftIn[2]) : 0;
    return inch === null ? null : (ft * 12 + inch) * INCH;
  }
  const withUnit = t.match(/^(.+?)\s*(mm|cm|m|in|inch|inches|"|ft|feet|')$/);
  if (withUnit) {
    const v = num(withUnit[1]);
    if (v === null) return null;
    const u = withUnit[2];
    if (u === "mm") return v / 1000;
    if (u === "cm") return v / 100;
    if (u === "m") return v;
    if (u === "ft" || u === "feet" || u === "'") return v * 0.3048;
    return v * INCH;
  }
  const v = num(t);
  if (v === null) return null;
  return fallback === "ft-in" ? v * 0.3048 : v / PER_M[fallback];
}
