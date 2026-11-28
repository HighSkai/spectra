/** Hand-drawn SVG history: RSSI per ESPresense node for Bluetooth, activity per minute for Wi-Fi. */
import { useMemo } from "react";
import type { History } from "../live/types";

const W = 284;
const H = 112;
const PAD = { l: 26, r: 6, t: 8, b: 16 };
const LO = -100;
const HI = -35;

/** Node line colours: violet at different lightness, so Bluetooth stays violet. */
export function nodeColor(i: number): string {
  return `hsl(${258 + (i % 3) * 6}, 100%, ${78 - (i % 5) * 9}%)`;
}

export function SignalChart({ history, kind, hours, nodeNames }: {
  history: History | null;
  kind: "wifi" | "ble";
  hours: number;
  nodeNames: Record<string, string>;
}) {
  const now = history?.now ?? Date.now() / 1000;
  const since = now - hours * 3600;
  const x = (t: number) => PAD.l + ((t - since) / (now - since)) * (W - PAD.l - PAD.r);
  const yR = (r: number) => PAD.t + (1 - (Math.min(Math.max(r, LO), HI) - LO) / (HI - LO)) * (H - PAD.t - PAD.b);
  const yA = (a: number) => PAD.t + (1 - Math.min(Math.max(a, 0), 1)) * (H - PAD.t - PAD.b);

  const lines = useMemo(() => {
    if (!history || kind !== "ble") return [];
    return Object.entries(history.signal).map(([node, pts], i) => {
      let d = "";
      let prev = -Infinity;
      for (const [ts, rssi] of pts) {
        if (ts < since) continue;
        d += `${ts - prev > 60 ? "M" : "L"}${x(ts).toFixed(1)},${yR(rssi).toFixed(1)}`;
        prev = ts;
      }
      const last = pts[pts.length - 1];
      return { node, d, color: nodeColor(i), last: last ? last[1] : null };
    });
  }, [history, kind, hours]); // eslint-disable-line react-hooks/exhaustive-deps

  const ticks = useMemo(() => {
    const step = hours <= 1 ? 900 : hours <= 6 ? 3600 : 4 * 3600;
    const out: { t: number; label: string }[] = [];
    for (let t = Math.ceil(since / step) * step; t < now; t += step) {
      const d = new Date(t * 1000);
      out.push({ t, label: `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}` });
    }
    return out;
  }, [since, now, hours]);

  const empty = !history || (kind === "ble" ? lines.every((l) => !l.d) : history.activity.length === 0);
  return (
    <div className="chart">
      <svg width="100%" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img"
           aria-label={kind === "ble" ? "Signal strength history" : "Activity history"}>
        {(kind === "ble" ? [-90, -70, -50] : [0.25, 0.5, 0.75]).map((v) => (
          <g key={v}>
            <line x1={PAD.l} x2={W - PAD.r} y1={kind === "ble" ? yR(v) : yA(v)} y2={kind === "ble" ? yR(v) : yA(v)}
                  className="grid" />
            <text x={PAD.l - 4} y={(kind === "ble" ? yR(v) : yA(v)) + 3} className="axis" textAnchor="end">
              {kind === "ble" ? v : `${v * 100}`}
            </text>
          </g>
        ))}
        {ticks.map((t) => (
          <text key={t.t} x={x(t.t)} y={H - 3} className="axis" textAnchor="middle">{t.label}</text>
        ))}
        {kind === "ble" && lines.map((l) => (
          <path key={l.node} d={l.d} stroke={l.color} className="series" />
        ))}
        {kind === "wifi" && history?.activity.filter(([ts]) => ts >= since).map(([ts, score]) => (
          <rect key={ts} x={x(ts)} y={yA(score)} width={Math.max(((W - PAD.l - PAD.r) / (hours * 60)) * 0.8, 0.6)}
                height={Math.max(yA(0) - yA(score), 0.5)} className="act" />
        ))}
        {kind === "wifi" && history?.events.filter((e) => e.ts >= since && (e.type === "online" || e.type === "offline"))
          .map((e) => <line key={e.id} x1={x(e.ts)} x2={x(e.ts)} y1={PAD.t} y2={H - PAD.b}
                            className={e.type === "online" ? "mark on" : "mark off"} />)}
      </svg>
      {empty && <div className="chart-empty mono">{history ? "no history yet" : "loading"}</div>}
      {kind === "ble" && lines.length > 0 && (
        <div className="legend mono">
          {lines.map((l) => (
            <span key={l.node}><i style={{ background: l.color }} />{nodeNames[l.node] ?? l.node}
              {l.last !== null && <b>{Math.round(l.last)}</b>}</span>
          ))}
        </div>
      )}
      <div className="chart-caption mono">{kind === "ble" ? "dBm per node" : "activity per minute (%)"}</div>
    </div>
  );
}
