/** Tool and UI icons: 20x20, 1.5 px strokes in currentColor, drawn for Spectra. */
import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement> & { size?: number };

function Svg({ size = 20, children, ...rest }: P) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth={1.5}
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...rest}>
      {children}
    </svg>
  );
}

export const Icon = {
  navigate: (p: P) => (
    <Svg {...p}><path d="M5 3l10 6.5-4.4 1.1L13 15.5l-1.9.9-2.4-4.9L5.5 14.6z" fill="currentColor" fillOpacity={0.15} /></Svg>
  ),
  orbit: (p: P) => (
    <Svg {...p}><ellipse cx="10" cy="10" rx="7.5" ry="3.2" /><circle cx="10" cy="10" r="2" fill="currentColor" /><path d="M14.5 5.6l2.2.3-.6 2.1" /></Svg>
  ),
  walk: (p: P) => (
    <Svg {...p}><circle cx="11" cy="3.8" r="1.6" /><path d="M8 18l2.2-5.2L12.6 15v3M10.2 12.8L9.6 8.6 7 10.4 6 13M9.6 8.6l2.6-.8 1.6 2.6 2.2.6" /></Svg>
  ),
  distance: (p: P) => (
    <Svg {...p}><path d="M3 6v8M17 6v8M3 10h14" /><path d="M5.5 8L3 10l2.5 2M14.5 8L17 10l-2.5 2" /></Svg>
  ),
  path: (p: P) => (
    <Svg {...p}><path d="M3 15l5-8 4 5 5-8" /><circle cx="3" cy="15" r="1.4" fill="currentColor" /><circle cx="8" cy="7" r="1.4" fill="currentColor" /><circle cx="12" cy="12" r="1.4" fill="currentColor" /><circle cx="17" cy="4" r="1.4" fill="currentColor" /></Svg>
  ),
  area: (p: P) => (
    <Svg {...p}><path d="M4 5l11-1.5L17 15 6 16.5z" fill="currentColor" fillOpacity={0.18} /><path d="M7 16l8-11M5 11l5-7" strokeOpacity={0.5} /></Svg>
  ),
  angle: (p: P) => (
    <Svg {...p}><path d="M3 16h14M3 16L13 4" /><path d="M8.6 16a5.6 5.6 0 00-1.9-4.2" /></Svg>
  ),
  height: (p: P) => (
    <Svg {...p}><path d="M2.5 17.5h15M10 3v14M7.5 5.5L10 3l2.5 2.5M7.5 14.5L10 17l2.5-2.5" /><path d="M5 3h10" strokeOpacity={0.5} /></Svg>
  ),
  planes: (p: P) => (
    <Svg {...p}><path d="M3 3v14M17 3v14" strokeWidth={2.2} /><path d="M5.5 10h9M7.5 8l-2 2 2 2M12.5 8l2 2-2 2" /></Svg>
  ),
  point: (p: P) => (
    <Svg {...p}><circle cx="10" cy="10" r="4.5" /><path d="M10 1.5v4M10 14.5v4M1.5 10h4M14.5 10h4" /></Svg>
  ),
  eye: (p: P) => (
    <Svg {...p}><path d="M1.8 10S5 4.5 10 4.5 18.2 10 18.2 10 15 15.5 10 15.5 1.8 10 1.8 10z" /><circle cx="10" cy="10" r="2.4" /></Svg>
  ),
  eyeOff: (p: P) => (
    <Svg {...p}><path d="M3 3l14 14M8.2 5a8.7 8.7 0 0110 5s-1 1.8-2.9 3.3M5.2 6.6C3 8.2 1.8 10 1.8 10S5 15.5 10 15.5c1.3 0 2.5-.3 3.5-.8" /></Svg>
  ),
  trash: (p: P) => (
    <Svg {...p}><path d="M3.5 5.5h13M8 5.5V3.8h4v1.7M5.2 5.5l.8 11h8l.8-11M8.5 8.5v5M11.5 8.5v5" /></Svg>
  ),
  plus: (p: P) => <Svg {...p}><path d="M10 4v12M4 10h12" /></Svg>,
  folder: (p: P) => (
    <Svg {...p}><path d="M2.5 5.5V15a1 1 0 001 1h13a1 1 0 001-1V7.5a1 1 0 00-1-1H9.2L7.6 4.5H3.5a1 1 0 00-1 1z" /></Svg>
  ),
  play: (p: P) => <Svg {...p}><path d="M6 4l10 6-10 6z" fill="currentColor" fillOpacity={0.2} /></Svg>,
  stop: (p: P) => <Svg {...p}><rect x="5" y="5" width="10" height="10" rx="1" fill="currentColor" fillOpacity={0.2} /></Svg>,
  check: (p: P) => <Svg {...p}><path d="M4 10.5l4 4L16 6" /></Svg>,
  warn: (p: P) => (
    <Svg {...p}><path d="M10 3L2 17h16z" /><path d="M10 8v4.5M10 14.6v.2" /></Svg>
  ),
  dot: (p: P) => <Svg {...p}><circle cx="10" cy="10" r="2.5" fill="currentColor" /></Svg>,
  chevron: (p: P) => <Svg {...p}><path d="M7 5l5 5-5 5" /></Svg>,
  chevronDown: (p: P) => <Svg {...p}><path d="M5 7.5l5 5 5-5" /></Svg>,
  close: (p: P) => <Svg {...p}><path d="M5 5l10 10M15 5L5 15" /></Svg>,
  grid: (p: P) => (
    <Svg {...p}><path d="M2.5 7.5h15M2.5 12.5h15M7.5 2.5v15M12.5 2.5v15" strokeOpacity={0.8} /><rect x="2.5" y="2.5" width="15" height="15" rx="1" /></Svg>
  ),
  layers: (p: P) => (
    <Svg {...p}><path d="M10 3l7.5 4L10 11 2.5 7z" /><path d="M2.5 10.5L10 14.5l7.5-4M2.5 13.8L10 17.8l7.5-4" /></Svg>
  ),
  splat: (p: P) => (
    <Svg {...p}><ellipse cx="7" cy="8" rx="4" ry="2.6" transform="rotate(-25 7 8)" fill="currentColor" fillOpacity={0.25} /><ellipse cx="13" cy="12" rx="3.4" ry="2" transform="rotate(30 13 12)" fill="currentColor" fillOpacity={0.4} /><ellipse cx="8.5" cy="14" rx="2.2" ry="1.3" fill="currentColor" fillOpacity={0.55} /></Svg>
  ),
  mesh: (p: P) => (
    <Svg {...p}><path d="M3 15L8 4l9 5-3 8z" /><path d="M8 4l-1 7 7 6M3 15l4-4 10-2" strokeOpacity={0.65} /></Svg>
  ),
  ruler: (p: P) => (
    <Svg {...p}><rect x="2" y="6.5" width="16" height="7" rx="1" /><path d="M5 6.5v3M8 6.5v2M11 6.5v3M14 6.5v2" /></Svg>
  ),
  section: (p: P) => (
    <Svg {...p}><path d="M3 6.5l7-3.5 7 3.5v7L10 17l-7-3.5z" strokeDasharray="2 1.6" /><path d="M3 6.5L10 10l7-3.5M10 10v7" /></Svg>
  ),
  frame: (p: P) => (
    <Svg {...p}><path d="M3 7V3h4M13 3h4v4M17 13v4h-4M7 17H3v-4" /><rect x="7" y="7" width="6" height="6" rx="1" /></Svg>
  ),
  undo: (p: P) => <Svg {...p}><path d="M7 4L3 8l4 4" /><path d="M3 8h9a5 5 0 010 10H8" /></Svg>,
  redo: (p: P) => <Svg {...p}><path d="M13 4l4 4-4 4" /><path d="M17 8H8a5 5 0 000 10h4" /></Svg>,
  download: (p: P) => <Svg {...p}><path d="M10 3v10M6 9l4 4 4-4M3.5 12.5V16a1 1 0 001 1h11a1 1 0 001-1v-3.5" /></Svg>,
  export: (p: P) => <Svg {...p}><path d="M10 3v10M6 7l4-4 4 4M3.5 12.5V16a1 1 0 001 1h11a1 1 0 001-1v-3.5" /></Svg>,
  calibrate: (p: P) => (
    <Svg {...p}><path d="M3 15.5L15.5 3 17 4.5 4.5 17z" /><path d="M6.2 12.3l1.4 1.4M8.4 10.1l1 1M10.6 7.9l1.4 1.4M12.8 5.7l1 1" /></Svg>
  ),
  snapVertex: (p: P) => <Svg {...p}><rect x="6" y="6" width="8" height="8" /><path d="M2 16l4-2M18 4l-4 2" strokeOpacity={0.6} /></Svg>,
  snapEdge: (p: P) => <Svg {...p}><path d="M3 15.5L10 4l7 11.5" /><circle cx="10" cy="4.5" r="2" fill="currentColor" /></Svg>,
  snapPlane: (p: P) => <Svg {...p}><path d="M2.5 13.5l5-7h10l-5 7z" fill="currentColor" fillOpacity={0.2} /><circle cx="10" cy="10" r="1.5" fill="currentColor" /></Svg>,
  camera: (p: P) => (
    <Svg {...p}><path d="M2.5 6.5h3l1.5-2h6l1.5 2h3v9h-15z" /><circle cx="10" cy="11" r="3" /></Svg>
  ),
  process: (p: P) => (
    <Svg {...p}><path d="M3 5h8M3 10h14M3 15h6" /><circle cx="14" cy="5" r="2" /><circle cx="12" cy="15" r="2" /></Svg>
  ),
  info: (p: P) => <Svg {...p}><circle cx="10" cy="10" r="7.5" /><path d="M10 9v5M10 6.2v.2" /></Svg>,
  home: (p: P) => <Svg {...p}><path d="M3 9.5L10 3.5l7 6V17h-4.5v-5h-5v5H3z" /></Svg>,
  more: (p: P) => <Svg {...p}><circle cx="5" cy="10" r="1" fill="currentColor" /><circle cx="10" cy="10" r="1" fill="currentColor" /><circle cx="15" cy="10" r="1" fill="currentColor" /></Svg>,
  phone: (p: P) => <Svg {...p}><rect x="5.5" y="2" width="9" height="16" rx="2" /><circle cx="12" cy="5" r="1.2" /><path d="M8.5 15.5h3" /></Svg>,
  video: (p: P) => <Svg {...p}><rect x="2.5" y="5" width="11" height="10" rx="1" /><path d="M13.5 8.5l4-2.5v8l-4-2.5" /></Svg>,
};

/** The Spectra mark (also the favicon and docs/assets/logo.svg). */
export function Logo({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 128 128" aria-hidden="true">
      <rect width="128" height="128" rx="26" fill="#1c2d3e" />
      <path d="M27 62 L64 32 L101 62 V98 H27 Z" fill="none" stroke="#31a8ff" strokeWidth="9" strokeLinejoin="round" />
      <path d="M38 82 H90 M38 73 V91 M90 73 V91" fill="none" stroke="#ffffff" strokeWidth="7" strokeLinecap="round" />
    </svg>
  );
}
