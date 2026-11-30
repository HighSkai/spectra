/** The right-hand dock: Layers, Measurements, Properties and Process panels. */
import { useEffect, useRef, useState } from "react";
import { cmd } from "../commands";
import { compute, contextFor, TYPE_NAMES } from "../lib/measure";
import { formatAngle, formatArea, formatLength, formatSmall } from "../lib/units";
import { useApp } from "../state/app";
import { useMeasure } from "../state/measure";
import { useView } from "../state/view";
import type { MeasureType, Vec3 } from "../types";
import { formatResult } from "../three/Measurements";
import { Icon } from "./Icons";

export function Panel({ title, open, onToggle, children, actions, grow }: {
  title: string; open: boolean; onToggle: () => void; children: React.ReactNode; actions?: React.ReactNode; grow?: boolean;
}) {
  return (
    <section className={`panel${open ? "" : " collapsed"}${grow ? " grow" : ""}`}>
      <header className="panel-head">
        <button className="panel-tab" onClick={onToggle} aria-expanded={open}>
          <Icon.chevronDown size={12} className={open ? "" : "rot"} /> {title}
        </button>
        <div className="panel-actions">{actions}</div>
      </header>
      {open && <div className="panel-body">{children}</div>}
    </section>
  );
}

function Eye({ on, onClick, title }: { on: boolean; onClick: () => void; title: string }) {
  return (
    <button className={`eye${on ? "" : " off"}`} onClick={onClick} title={title} aria-pressed={on}>
      {on ? <Icon.eye size={16} /> : <Icon.eyeOff size={16} />}
    </button>
  );
}

// ------------------------------------------------------------------ Layers

function DualRange({ lo, hi, min, max, onChange }: { lo: number; hi: number; min: number; max: number; onChange: (lo: number, hi: number) => void }) {
  const step = 0.01;
  const pct = (v: number) => ((v - min) / (max - min || 1)) * 100;
  return (
    <div className="dual">
      <div className="dual-track"><i style={{ left: `${pct(lo)}%`, right: `${100 - pct(hi)}%` }} /></div>
      <input type="range" min={min} max={max} step={step} value={lo} onChange={(e) => onChange(Math.min(+e.target.value, hi - 0.02), hi)} />
      <input type="range" min={min} max={max} step={step} value={hi} onChange={(e) => onChange(lo, Math.max(+e.target.value, lo + 0.02))} />
    </div>
  );
}

export function LayersPanel() {
  const open = useApp((s) => s.prefs.panels.layers);
  const layers = useView((s) => s.layers);
  const section = useView((s) => s.section);
  const manifest = useView((s) => s.manifest);
  const units = useApp((s) => s.prefs.units);
  const set = useView.getState().setLayers;
  const hasSplat = !!manifest?.assets.splats?.length;
  const b = manifest?.bounds;
  const axes = ["X", "Y", "Z"];
  return (
    <Panel title="Layers" open={open} onToggle={() => cmd.togglePanel("layers")}>
      <div className="layer-row">
        <Eye on={layers.splat && hasSplat} onClick={() => hasSplat && set({ splat: !layers.splat })} title="Show the splat" />
        <Icon.splat size={16} />
        <span className="layer-name">Gaussian splat</span>
        <span className="layer-meta">{hasSplat ? "" : "not trained"}</span>
      </div>
      <div className="layer-row">
        <Eye on={layers.mesh} onClick={() => set({ mesh: !layers.mesh })} title="Show the LiDAR mesh" />
        <Icon.mesh size={16} />
        <span className="layer-name">LiDAR mesh</span>
        <select className="select small" value={layers.meshStyle} onChange={(e) => set({ meshStyle: e.target.value as typeof layers.meshStyle, mesh: true })}>
          <option value="shaded">Shaded</option>
          <option value="wire">Wireframe</option>
          <option value="xray">X-ray</option>
        </select>
      </div>
      {layers.mesh && layers.meshStyle === "shaded" && (
        <div className="layer-sub">
          <span>Opacity</span>
          <input type="range" min={0.1} max={1} step={0.05} value={layers.meshOpacity} onChange={(e) => set({ meshOpacity: +e.target.value })} />
          <span className="mono">{Math.round(layers.meshOpacity * 100)}%</span>
        </div>
      )}
      <div className="layer-row">
        <Eye on={layers.measurements} onClick={() => set({ measurements: !layers.measurements })} title="Show measurements" />
        <Icon.ruler size={16} />
        <span className="layer-name">Measurements</span>
        <label className="check small"><input type="checkbox" checked={layers.labels} onChange={() => set({ labels: !layers.labels })} /> Labels</label>
      </div>
      <div className="layer-row">
        <Eye on={layers.grid} onClick={() => set({ grid: !layers.grid })} title="Show the floor grid" />
        <Icon.grid size={16} />
        <span className="layer-name">Grid</span>
        <span className="layer-meta">10 cm / 1 m</span>
      </div>
      <div className="layer-row">
        <Eye on={section.enabled} onClick={cmd.toggleSection} title="Section box" />
        <Icon.section size={16} />
        <span className="layer-name">Section box</span>
        <button className="link" onClick={() => useView.getState().resetSection()}>Reset</button>
      </div>
      {section.enabled && b && (
        <div className="section-box">
          {axes.map((a, i) => (
            <div key={a} className="section-row">
              <span className={`axis-chip ${a.toLowerCase()}`}>{a}</span>
              <DualRange lo={section.min[i]} hi={section.max[i]} min={b.min[i] - 0.1} max={b.max[i] + 0.1}
                         onChange={(lo, hi) => {
                           const min = [...section.min] as Vec3;
                           const max = [...section.max] as Vec3;
                           min[i] = lo;
                           max[i] = hi;
                           useView.getState().setSection({ min, max });
                         }} />
              <span className="mono section-val">{formatLength(section.max[i] - section.min[i], units === "ft-in" ? "ft-in" : "m", 2)}</span>
            </div>
          ))}
          {manifest.floors.length > 0 && (
            <div className="section-floors">
              <span>Cut above</span>
              {manifest.floors.map((f) => (
                <button key={f.id} className="btn small" title={`Hide everything above ${f.name}'s ceiling`}
                        onClick={() => useView.getState().setSection({
                          min: [section.min[0], f.elevation - 0.1, section.min[2]],
                          max: [section.max[0], f.ceiling - 0.05, section.max[2]],
                        })}>
                  {f.name}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </Panel>
  );
}

// ------------------------------------------------------------------ Measurements list

const TYPE_ICONS: Record<MeasureType, (p: { size?: number }) => React.ReactElement> = {
  distance: Icon.distance, path: Icon.path, area: Icon.area, angle: Icon.angle, height: Icon.height, planes: Icon.planes, point: Icon.point,
};

export function MeasurementsPanel() {
  const open = useApp((s) => s.prefs.panels.measurements);
  const items = useMeasure((s) => s.doc.items);
  const selected = useMeasure((s) => s.selected);
  const cal = useMeasure((s) => s.doc.calibration);
  const prefs = useApp((s) => s.prefs);
  const ctx = contextFor(cal, prefs.scanSigmaMm / 1000);
  const [editing, setEditing] = useState<string | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    listRef.current?.querySelector(".m-row.sel")?.scrollIntoView({ block: "nearest" });
  }, [selected]);
  return (
    <Panel title={`Measurements${items.length ? ` (${items.length})` : ""}`} open={open} grow onToggle={() => cmd.togglePanel("measurements")}
           actions={<>
             <button className="icon-btn" title="Export as CSV (Ctrl+E)" onClick={() => void cmd.exportCsv()}><Icon.export size={16} /></button>
             <button className="icon-btn" title="Delete the selected measurement (Del)" disabled={!selected} onClick={cmd.deleteSelected}><Icon.trash size={16} /></button>
           </>}>
      <div className="m-list" ref={listRef}>
        {!items.length && <div className="empty">No measurements yet. Pick a tool on the left (M for distance) and click on the scan.</div>}
        {items.map((m) => {
          const I = TYPE_ICONS[m.type];
          return (
            <div key={m.id} className={`m-row${m.id === selected ? " sel" : ""}${m.visible ? "" : " hidden"}`}
                 onClick={() => useMeasure.getState().select(m.id)} onDoubleClick={() => setEditing(m.id)}>
              <Eye on={m.visible} onClick={() => useMeasure.getState().update(m.id, { visible: !m.visible })} title="Show or hide" />
              <span className="m-icon"><I size={16} /></span>
              {editing === m.id ? (
                <input className="m-edit" autoFocus defaultValue={m.name}
                       onBlur={(e) => {
                         useMeasure.getState().update(m.id, { name: e.target.value.trim() || m.name });
                         setEditing(null);
                       }}
                       onKeyDown={(e) => {
                         if (e.key === "Enter") (e.target as HTMLInputElement).blur();
                         if (e.key === "Escape") setEditing(null);
                         e.stopPropagation();
                       }} />
              ) : (
                <span className="m-name" title={m.name}>{m.name}{cal?.referenceId === m.id ? " ◆" : ""}</span>
              )}
              <span className="m-value mono">{formatResult(m, prefs.units, prefs.decimals, ctx, false)}</span>
            </div>
          );
        })}
      </div>
    </Panel>
  );
}

// ------------------------------------------------------------------ Properties

function Row({ k, v, mono = true }: { k: string; v: React.ReactNode; mono?: boolean }) {
  return (
    <div className="prop-row"><span className="prop-k">{k}</span><span className={`prop-v${mono ? " mono" : ""}`}>{v}</span></div>
  );
}

function SelectedProps() {
  const m = useMeasure((s) => s.doc.items.find((i) => i.id === s.selected) ?? null);
  const cal = useMeasure((s) => s.doc.calibration);
  const prefs = useApp((s) => s.prefs);
  if (!m) return null;
  const ctx = contextFor(cal, prefs.scanSigmaMm / 1000);
  const r = compute(m, ctx);
  const u = prefs.units;
  const fmt = (kind: string, v: number) => kind === "angle" ? formatAngle(v) : kind === "area" ? formatArea(v, u, prefs.decimals)
    : kind === "point" ? String(v) : formatLength(v, u, prefs.decimals);
  const sigma = r ? (r.kind === "angle" ? formatAngle(2 * r.sigma) : r.kind === "area" ? formatArea(2 * r.sigma, u) : formatSmall(2 * r.sigma, u)) : "";
  return (
    <div className="props">
      <input className="prop-title" value={m.name} onChange={(e) => useMeasure.getState().update(m.id, { name: e.target.value })}
             onKeyDown={(e) => e.stopPropagation()} />
      <div className="prop-type">{TYPE_NAMES[m.type]}{cal?.referenceId === m.id ? " · calibration reference" : ""}</div>
      {r && r.kind !== "point" && (
        <div className="prop-value">
          <span className="mono">{fmt(r.kind, r.value)}</span>
          {prefs.showUncertainty && <span className="prop-sigma mono" title="Estimated 95% range: pick precision, scan accuracy and scale">±{sigma}</span>}
        </div>
      )}
      {r?.warning && <div className="prop-warn"><Icon.warn size={14} /> {r.warning}</div>}
      <div className="prop-group">
        {r?.parts.map((p) => <Row key={p.label} k={p.label} v={p.kind === "coord" ? formatLength(p.value, u, prefs.decimals) : fmt(p.kind, p.value)} />)}
      </div>
      <div className="prop-group">
        <div className="prop-sub">Points</div>
        {m.points.map((p, i) => (
          <Row key={i} k={`${i + 1} · ${m.snaps[i] ?? "surface"}`} v={p.map((c) => (Math.abs(c) < 5e-4 ? 0 : c).toFixed(3)).join("  ")} />
        ))}
      </div>
      <textarea className="prop-note" placeholder="Note" value={m.note ?? ""} onKeyDown={(e) => e.stopPropagation()}
                onChange={(e) => useMeasure.getState().update(m.id, { note: e.target.value })} />
      <div className="prop-actions">
        <button className="btn" onClick={cmd.frameSelection}><Icon.frame size={14} /> Frame</button>
        {["distance", "planes", "height"].includes(m.type) && (
          <button className="btn" onClick={cmd.calibrate}><Icon.calibrate size={14} /> Calibrate…</button>
        )}
        <button className="btn danger" onClick={cmd.deleteSelected}><Icon.trash size={14} /> Delete</button>
      </div>
    </div>
  );
}

function ProjectProps() {
  const project = useApp((s) => s.project);
  const manifest = useView((s) => s.manifest);
  const cal = useMeasure((s) => s.doc.calibration);
  const units = useApp((s) => s.prefs.units);
  if (!project) return null;
  const b = manifest?.bounds;
  const tier = manifest?.assets.splats?.find((t) => t.id === "high") ?? manifest?.assets.splats?.[0];
  return (
    <div className="props">
      <div className="prop-type">Project</div>
      <Row k="Name" v={project.name} mono={false} />
      <Row k="Capture" v={project.kindTitle} mono={false} />
      {b && <Row k="Extent (x · y · z)" v={`${formatLength(b.max[0] - b.min[0], units, 2)} · ${formatLength(b.max[1] - b.min[1], units, 2)} · ${formatLength(b.max[2] - b.min[2], units, 2)}`} />}
      {project.mesh && <Row k="Mesh" v={`${project.mesh.triangles.toLocaleString()} triangles`} />}
      {tier && <Row k="Splat" v={`${tier.count.toLocaleString()} Gaussians`} />}
      {project.capture && (
        <>
          <Row k="Photos used" v={`${project.capture.frames_used} of ${project.capture.frames_total}`} />
          <Row k="Photos → mesh" v={`${formatSmall(project.capture.registration.rmse_m, units)} rms, ${Math.round(project.capture.registration.fitness * 100)}% fit`} />
        </>
      )}
      {project.alignment?.fitness !== undefined && <Row k="Splat → mesh" v={`${Math.round(project.alignment.fitness * 100)}% within 5 cm (${project.alignment.verdict ?? ""})`} />}
      <Row k="Scale" v={cal ? `×${cal.scale.toFixed(5)} from "${cal.referenceName}"` : "LiDAR (not calibrated)"} mono={false} />
      <div className="prop-hint">Select a measurement to see its details. For the best accuracy, measure something you know (a door, a 60 cm tile) and use Edit → Calibrate Scale.</div>
    </div>
  );
}

export function PropertiesPanel() {
  const open = useApp((s) => s.prefs.panels.properties);
  const selected = useMeasure((s) => s.selected);
  return (
    <Panel title="Properties" open={open} onToggle={() => cmd.togglePanel("properties")}>
      {selected ? <SelectedProps /> : <ProjectProps />}
    </Panel>
  );
}

// ------------------------------------------------------------------ Process

export function ProcessPanel() {
  const open = useApp((s) => s.prefs.panels.process);
  const project = useApp((s) => s.project);
  const job = useApp((s) => s.job);
  const log = useApp((s) => s.log);
  const [showLog, setShowLog] = useState(false);
  const logRef = useRef<HTMLPreElement>(null);
  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [log, showLog]);
  if (!project) return null;
  const busy = job?.state === "running" || job?.state === "queued";
  const runningStep = busy ? job?.steps[job.current]?.id : null;
  const remaining = project.steps.filter((s) => !s.done && !s.blocked);
  return (
    <Panel title="Process" open={open} onToggle={() => cmd.togglePanel("process")}
           actions={busy ? <button className="icon-btn" title="Cancel" onClick={cmd.cancel}><Icon.stop size={16} /></button>
             : <button className="icon-btn" title="Process remaining steps" disabled={!remaining.length} onClick={() => cmd.process()}><Icon.play size={16} /></button>}>
      <ol className="steps">
        {project.steps.map((s) => {
          const running = s.id === runningStep;
          const state = running ? "running" : s.done ? "done" : s.blocked ? "blocked" : "todo";
          return (
            <li key={s.id} className={`step ${state}`} title={s.blocked ?? ""}>
              <span className="step-icon">
                {state === "done" ? <Icon.check size={14} /> : state === "running" ? <span className="spin" /> : state === "blocked" ? <Icon.warn size={14} /> : <Icon.dot size={14} />}
              </span>
              <span className="step-name">{s.title}</span>
              {running && <span className="step-pct mono">{Math.round((job?.progress ?? 0) * 100)}%</span>}
              {!busy && s.done && <button className="link" onClick={() => cmd.process([s.id, ...project.steps.slice(project.steps.indexOf(s) + 1).filter((x) => !x.blocked).map((x) => x.id)])}>Re-run</button>}
            </li>
          );
        })}
      </ol>
      {busy && (
        <div className="job">
          <div className="progress"><i style={{ width: `${Math.round((job?.progress ?? 0) * 100)}%` }} /></div>
          <div className="job-msg">{job?.message || "Starting…"}</div>
        </div>
      )}
      {job?.state === "failed" && <div className="prop-warn"><Icon.warn size={14} /> {job.error}</div>}
      {project.steps.find((s) => s.blocked && s.id === "train") && (
        <div className="prop-hint">{project.steps.find((s) => s.id === "train")!.blocked}. You can measure on the LiDAR mesh now; the splat is added after training.</div>
      )}
      {project.capture?.notes?.map((n) => <div key={n} className="prop-hint">⚠ {n}</div>)}
      <div className="log-head">
        <button className="link" onClick={() => setShowLog(!showLog)}>{showLog ? "Hide log" : "Show log"}</button>
        {!busy && remaining.length > 0 && <button className="btn primary small" onClick={() => cmd.process()}>Process</button>}
      </div>
      {showLog && <pre className="log mono" ref={logRef}>{log.map((l) => l.text).join("\n") || "No output yet."}</pre>}
    </Panel>
  );
}
