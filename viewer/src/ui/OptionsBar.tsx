/** The options bar under the menus: settings for the active tool, like Photoshop's. */
import { cmd, TOOLS } from "../commands";
import { UNIT_OPTIONS } from "../lib/units";
import { useApp } from "../state/app";
import { useMeasure } from "../state/measure";
import { useView } from "../state/view";
import type { AxisLock, Units } from "../types";
import { Icon } from "./Icons";

function Seg<T extends string>({ value, options, onChange, title }: {
  value: T; options: { id: T; label: string; title?: string }[]; onChange: (v: T) => void; title?: string;
}) {
  return (
    <div className="seg" role="radiogroup" aria-label={title}>
      {options.map((o) => (
        <button key={o.id} role="radio" aria-checked={value === o.id} className={value === o.id ? "on" : ""}
                title={o.title} onClick={() => onChange(o.id)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

function Toggle({ on, onClick, title, children }: { on: boolean; onClick: () => void; title: string; children: React.ReactNode }) {
  return (
    <button className={`opt-toggle${on ? " on" : ""}`} aria-pressed={on} title={title} onClick={onClick}>
      {children}
    </button>
  );
}

export function UnitsSelect() {
  const units = useApp((s) => s.prefs.units);
  return (
    <select className="select" value={units} title="Units" onChange={(e) => useApp.getState().setPrefs({ units: e.target.value as Units })}>
      {UNIT_OPTIONS.map((u) => <option key={u.id} value={u.id}>{u.label}</option>)}
    </select>
  );
}

export function OptionsBar() {
  const tool = useMeasure((s) => s.tool);
  const snap = useMeasure((s) => s.snap);
  const axis = useMeasure((s) => s.axis);
  const layers = useView((s) => s.layers);
  const hasSplat = useView((s) => !!s.manifest?.assets.splats?.length);
  const orbitAtCursor = useApp((s) => s.prefs.orbitAtCursor);
  const t = TOOLS.find((x) => x.id === tool)!;
  const render = layers.mesh && layers.meshStyle === "xray" ? "xray" : layers.splat && layers.mesh ? "both" : layers.splat ? "splat" : "mesh";

  return (
    <div className="optionsbar">
      <div className="opt-tool">{t.label}</div>
      <div className="opt-sep" />
      {tool === "navigate" ? (
        <>
          <span className="opt-label">Display</span>
          <Seg value={render} title="Display" onChange={(v) => cmd.renderMode(v)} options={[
            ...(hasSplat ? [{ id: "splat" as const, label: "Splat", title: "Gaussian splat (1)" }] : []),
            { id: "mesh", label: "Mesh", title: "LiDAR mesh (2)" },
            ...(hasSplat ? [{ id: "both" as const, label: "Both", title: "Splat with mesh wireframe (3)" }] : []),
            { id: "xray", label: "X-Ray", title: "See-through mesh (4)" },
          ]} />
          <div className="opt-sep" />
          <span className="opt-label">View</span>
          <div className="seg">
            <button onClick={() => cmd.view("top")} title="Top (Num 7)">Top</button>
            <button onClick={() => cmd.view("front")} title="Front (Num 1)">Front</button>
            <button onClick={() => cmd.view("right")} title="Right (Num 3)">Right</button>
            <button onClick={() => cmd.view("iso")} title="Three-quarter (Num 0)">3/4</button>
          </div>
          <div className="opt-sep" />
          <Toggle on={orbitAtCursor} title="Orbit around the point under the cursor"
                  onClick={() => useApp.getState().setPrefs({ orbitAtCursor: !orbitAtCursor })}>
            <Icon.orbit size={16} /> Orbit at cursor
          </Toggle>
        </>
      ) : (
        <>
          <span className="opt-label">Snap</span>
          <Toggle on={snap.edge} title="Corners and edges: where fitted surfaces meet"
                  onClick={() => useMeasure.getState().setSnap({ edge: !snap.edge })}><Icon.snapEdge size={16} /> Edges</Toggle>
          <Toggle on={snap.plane} title="Fitted surface: averages out scan noise around the click"
                  onClick={() => useMeasure.getState().setSnap({ plane: !snap.plane })}><Icon.snapPlane size={16} /> Surfaces</Toggle>
          <Toggle on={snap.vertex} title="Mesh vertices (for clean, modelled meshes)"
                  onClick={() => useMeasure.getState().setSnap({ vertex: !snap.vertex })}><Icon.snapVertex size={16} /> Vertices</Toggle>
          <div className="opt-sep" />
          <span className="opt-label">Axis</span>
          <Seg<AxisLock> value={axis} title="Axis lock" onChange={(v) => useMeasure.getState().setAxis(v)} options={[
            { id: "free", label: "Free", title: "No constraint (hold Shift for the nearest axis)" },
            { id: "x", label: "X", title: "Lock to X (X)" },
            { id: "y", label: "Y", title: "Lock to vertical (Y)" },
            { id: "z", label: "Z", title: "Lock to Z (Z)" },
          ]} />
          <div className="opt-sep" />
          <span className="opt-label">Units</span>
          <UnitsSelect />
        </>
      )}
      <div className="opt-fill" />
      <div className="opt-hint">{t.hint}</div>
    </div>
  );
}
