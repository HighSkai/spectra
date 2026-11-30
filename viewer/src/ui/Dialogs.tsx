/** Modal dialogs: new project, calibration, preferences, updates, shortcuts, capture guide, about. */
import { useEffect, useState } from "react";
import { api, type DialogKind, type UpdateStatus } from "../api";
import { TOOLS } from "../commands";
import { compute, contextFor } from "../lib/measure";
import { formatLength, parseLength, UNIT_OPTIONS } from "../lib/units";
import { useApp } from "../state/app";
import { useMeasure } from "../state/measure";
import type { Units } from "../types";
import { Icon, Logo } from "./Icons";

function Modal({ title, children, footer, width = 520, onClose }: {
  title: string; children: React.ReactNode; footer?: React.ReactNode; width?: number; onClose?: () => void;
}) {
  const close = onClose ?? (() => useApp.getState().setDialog(null));
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="modal" style={{ width }} role="dialog" aria-label={title} onKeyDown={(e) => e.stopPropagation()}>
        <header className="modal-head">
          <span>{title}</span>
          <button className="icon-btn" title="Close" onClick={close}><Icon.close size={14} /></button>
        </header>
        <div className="modal-body">{children}</div>
        {footer && <footer className="modal-foot">{footer}</footer>}
      </div>
    </div>
  );
}

function PathField({ label, value, onChange, kinds, placeholder, multiple }: {
  label: string; value: string | string[]; onChange: (v: string | string[]) => void; kinds: { kind: DialogKind; label: string }[];
  placeholder: string; multiple?: boolean;
}) {
  const windowed = useApp((s) => !!s.info?.window);
  const text = Array.isArray(value) ? value.join("; ") : value;
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      <div className="field-row">
        <input className="input mono" value={text} placeholder={placeholder}
               onChange={(e) => onChange(multiple ? e.target.value.split(";").map((s) => s.trim()).filter(Boolean) : e.target.value)} />
        {windowed && kinds.map((k) => (
          <button key={k.kind} type="button" className="btn" onClick={async () => {
            const { paths } = await api.dialog(k.kind);
            if (paths.length) onChange(multiple ? paths : paths[0]);
          }}>{k.label}</button>
        ))}
      </div>
    </label>
  );
}

const KINDS = [
  { id: "posed", title: "iPhone capture", icon: Icon.phone, desc: "Video or photos, LiDAR depth and camera poses from one scan: Stray Scanner (free), 3d Scanner App 'All Data', or a transforms.json. Best: the splat lines up with the mesh by itself." },
  { id: "mesh", title: "LiDAR mesh only", icon: Icon.mesh, desc: "Just the scan's mesh (OBJ, GLB, PLY). Measure straight away; no splat." },
  { id: "mesh-video", title: "Mesh + video", icon: Icon.video, desc: "A LiDAR mesh plus a separate walkthrough video. COLMAP solves the video's camera poses (needs COLMAP)." },
] as const;

export function NewProjectDialog() {
  const [kind, setKind] = useState<(typeof KINDS)[number]["id"]>("posed");
  const [name, setName] = useState("");
  const [capture, setCapture] = useState("");
  const [mesh, setMesh] = useState("");
  const [videos, setVideos] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const info = useApp((s) => s.info);

  const create = async () => {
    setBusy(true);
    setError(null);
    try {
      const fallback = (capture || mesh).split(/[\\/]/).pop()?.replace(/\.[^.]+$/, "") ?? "";
      const { project } = await api.create({
        name: name.trim() || fallback || "Untitled scan", kind,
        capture: kind === "posed" ? capture.trim() : undefined,
        mesh: mesh.trim() || undefined,
        videos: kind === "mesh-video" ? videos : undefined,
      });
      useApp.getState().setDialog(null);
      await useApp.getState().openProject(project.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title="New Project" width={620} footer={<>
      <button className="link" onClick={() => useApp.getState().setDialog("guide")}>How to capture</button>
      <span className="fill" />
      <button className="btn" onClick={() => useApp.getState().setDialog(null)}>Cancel</button>
      <button className="btn primary" disabled={busy} onClick={() => void create()}>{busy ? "Creating…" : "Create and Process"}</button>
    </>}>
      <label className="field">
        <span className="field-label">Name</span>
        <input className="input" autoFocus value={name} placeholder="Living room" onChange={(e) => setName(e.target.value)} />
      </label>
      <div className="field-label">What did you capture?</div>
      <div className="kinds">
        {KINDS.map((k) => (
          <button key={k.id} className={`kind${kind === k.id ? " on" : ""}`} onClick={() => setKind(k.id)}>
            <k.icon size={22} />
            <span className="kind-title">{k.title}{k.id === "posed" ? <em> recommended</em> : null}</span>
            <span className="kind-desc">{k.desc}</span>
          </button>
        ))}
      </div>
      {kind === "posed" && (
        <PathField label="Capture export (folder or .zip)" value={capture} onChange={(v) => setCapture(v as string)}
                   placeholder="C:\Users\you\Downloads\scan.zip"
                   kinds={[{ kind: "capture-zip", label: "Zip…" }, { kind: "capture-folder", label: "Folder…" }]} />
      )}
      <PathField label={kind === "posed" ? "Mesh (optional: built from the LiDAR depth when the export has none)" : "LiDAR mesh"} value={mesh}
                 onChange={(v) => setMesh(v as string)} placeholder="Living room.obj" kinds={[{ kind: "mesh", label: "Browse…" }]} />
      {kind === "mesh-video" && (
        <PathField label="Walkthrough video(s)" value={videos} multiple onChange={(v) => setVideos(v as string[])}
                   placeholder="walkthrough.mp4" kinds={[{ kind: "videos", label: "Browse…" }]} />
      )}
      {kind !== "mesh" && info && !info.training.ready && (
        <div className="prop-hint"><Icon.warn size={14} /> {info.training.reason}. The project still opens with the LiDAR mesh for measuring; train the splat later from the Process panel.</div>
      )}
      {kind === "mesh-video" && info && !info.tools.colmap && <div className="prop-hint"><Icon.warn size={14} /> COLMAP isn't installed (see capture/README.md).</div>}
      {!info?.window && <div className="prop-hint">Running in a browser: type full paths (file dialogs need the Spectra window).</div>}
      {error && <div className="prop-warn"><Icon.warn size={14} /> {error}</div>}
    </Modal>
  );
}

export function CalibrateDialog() {
  const m = useMeasure((s) => s.doc.items.find((i) => i.id === s.selected) ?? null);
  const cal = useMeasure((s) => s.doc.calibration);
  const prefs = useApp((s) => s.prefs);
  const [text, setText] = useState("");
  const [units, setUnits] = useState<Units>(prefs.units);
  if (!m) return null;
  const raw = compute(m, contextFor(null, prefs.scanSigmaMm / 1000));
  const measured = raw?.value ?? 0;
  const known = parseLength(text, units);
  const scale = known && measured > 0 ? known / measured : null;
  const off = scale ? Math.abs(scale - 1) : 0;
  return (
    <Modal title="Calibrate Scale" width={480} footer={<>
      {cal && <button className="btn" onClick={() => {
        useMeasure.getState().setCalibration(null);
        useApp.getState().setDialog(null);
      }}>Clear calibration</button>}
      <span className="fill" />
      <button className="btn" onClick={() => useApp.getState().setDialog(null)}>Cancel</button>
      <button className="btn primary" disabled={!scale || scale < 0.5 || scale > 2} onClick={() => {
        useMeasure.getState().setCalibration({ scale: scale!, referenceId: m.id, referenceName: m.name, known: known!, measured, date: new Date().toISOString() });
        useApp.getState().setDialog(null);
        useApp.getState().toast(`Calibrated: every length is now scaled by ${scale!.toFixed(5)}.`, "ok");
      }}>Calibrate</button>
    </>}>
      <p className="dim">Measure something whose real size you know well (a door frame, a large tile, a tape laid on the floor), then type its real length. Every measurement in this project is then scaled to match. Longer references give better calibration.</p>
      <div className="prop-row"><span className="prop-k">Reference</span><span className="prop-v">{m.name}</span></div>
      <div className="prop-row"><span className="prop-k">Measured on the scan</span><span className="prop-v mono">{formatLength(measured, prefs.units, prefs.decimals)}</span></div>
      <label className="field">
        <span className="field-label">Real length</span>
        <div className="field-row">
          <input className="input mono" autoFocus value={text} placeholder={units === "ft-in" ? "6' 8\"" : "2.032"} onChange={(e) => setText(e.target.value)} />
          <select className="select" value={units} onChange={(e) => setUnits(e.target.value as Units)}>
            {UNIT_OPTIONS.map((u) => <option key={u.id} value={u.id}>{u.label}</option>)}
          </select>
        </div>
      </label>
      {scale && <div className="prop-row"><span className="prop-k">Scale factor</span><span className="prop-v mono">×{scale.toFixed(5)} ({scale >= 1 ? "+" : ""}{((scale - 1) * 100).toFixed(2)}%)</span></div>}
      {off > 0.05 && <div className="prop-warn"><Icon.warn size={14} /> That's {(off * 100).toFixed(1)}% off. LiDAR scale is usually within 1-2%: check the reference measurement and the number.</div>}
      {measured < 0.3 && <div className="prop-hint"><Icon.warn size={14} /> Short references calibrate poorly; use something over a metre if you can.</div>}
    </Modal>
  );
}

export function PrefsDialog() {
  const prefs = useApp((s) => s.prefs);
  const info = useApp((s) => s.info);
  const set = useApp.getState().setPrefs;
  return (
    <Modal title="Preferences" width={480} footer={<><span className="fill" /><button className="btn primary" onClick={() => useApp.getState().setDialog(null)}>Done</button></>}>
      <div className="prefs">
        <label className="field-inline"><span>Units</span>
          <select className="select" value={prefs.units} onChange={(e) => set({ units: e.target.value as Units })}>
            {UNIT_OPTIONS.map((u) => <option key={u.id} value={u.id}>{u.label}</option>)}
          </select>
        </label>
        <label className="field-inline"><span>Decimal places</span>
          <select className="select" value={prefs.decimals ?? "auto"} onChange={(e) => set({ decimals: e.target.value === "auto" ? null : +e.target.value })}>
            <option value="auto">Automatic</option>
            {[0, 1, 2, 3, 4].map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        </label>
        <label className="field-inline"><span>Scan accuracy (1σ)</span>
          <span className="field-row"><input className="input mono narrow" type="number" min={0.5} max={50} step={0.5} value={prefs.scanSigmaMm}
                 onChange={(e) => set({ scanSigmaMm: Math.max(0.5, Math.min(50, +e.target.value || 4)) })} /> mm</span>
        </label>
        <p className="dim small">How far the LiDAR mesh itself may be from the real surface. iPhone LiDAR is typically a few millimetres to a centimetre at room range. Used for the ± estimates.</p>
        <label className="check"><input type="checkbox" checked={prefs.showUncertainty} onChange={() => set({ showUncertainty: !prefs.showUncertainty })} /> Show ± uncertainty</label>
        <label className="check"><input type="checkbox" checked={prefs.orbitAtCursor} onChange={() => set({ orbitAtCursor: !prefs.orbitAtCursor })} /> Orbit around the point under the cursor</label>
        <label className="check"><input type="checkbox" checked={prefs.invertWheel} onChange={() => set({ invertWheel: !prefs.invertWheel })} /> Invert mouse wheel zoom</label>
        <div className="prop-row"><span className="prop-k">Projects folder</span><span className="prop-v mono small">{info?.projectsRoot}</span></div>

        <div className="prefs-section">Updates</div>
        <label className="check"><input type="checkbox" checked={prefs.updates.auto} onChange={() => set({ updates: { auto: !prefs.updates.auto } })} /> Check for and download updates automatically</label>
        <p className="dim small">{info?.installed
          ? "A downloaded update installs when you restart Spectra from the update notice, or when you close it."
          : "This copy runs from source, so it can only tell you about a new version; update it with git pull."}</p>
        <div><button className="btn" onClick={() => { useApp.getState().setDialog("updates"); void useApp.getState().checkUpdates(); }}>Check for Updates…</button></div>

        <div className="prefs-section">GPU training</div>
        <TrainingFolder />
      </div>
    </Modal>
  );
}

function TrainingFolder() {
  const prefs = useApp((s) => s.prefs);
  const info = useApp((s) => s.info);
  const set = useApp.getState().setPrefs;
  if (!info) return null;
  const refresh = () => setTimeout(() => void useApp.getState().refreshInfo(), 700); // after the preferences are saved
  const change = async () => {
    const { paths } = await api.dialog("training-folder");
    if (paths.length) {
      set({ trainingHome: paths[0] });
      refresh();
    }
  };
  return (
    <>
      <div className="prop-row"><span className="prop-k">Training folder</span><span className="prop-v mono small">{info.training.home}</span></div>
      <div className="field-row">
        {info.window && <button className="btn" onClick={() => void change()}>Change…</button>}
        {prefs.trainingHome && <button className="btn" onClick={() => { set({ trainingHome: null }); refresh(); }}>Use Default</button>}
        {info.training.canSetUp && <button className="btn" onClick={() => void useApp.getState().setupTraining()}>{info.training.ready ? "Run Setup Again…" : "Set Up GPU Training…"}</button>}
      </div>
      <p className="dim small">{info.training.ready ? "Ready: PyTorch and gsplat are installed here." : `${info.training.reason}.`} This folder
        holds PyTorch, gsplat and their compiled GPU code (several GB); updates leave it alone. To reuse a source checkout's setup, choose its capture folder.</p>
    </>
  );
}

function mb(bytes: number) {
  return bytes >= 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1e3))} kB`;
}

/** Release notes are markdown from our own releases: shown as text, with headings and bullets kept. */
function Notes({ text }: { text: string }) {
  const lines = text.split(/\r?\n/).map((l) => l.trimEnd()).filter((l, i, a) => l || (i > 0 && a[i - 1]));
  const strip = (l: string) => l.replace(/\*\*(.+?)\*\*/g, "$1").replace(/`([^`]+)`/g, "$1").replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
  return (
    <div className="update-notes">
      {lines.map((l, i) => {
        if (/^#{1,6}\s/.test(l)) return <h4 key={i}>{strip(l.replace(/^#+\s*/, ""))}</h4>;
        if (/^\s*[-*]\s/.test(l)) return <div key={i} className="note-li" style={{ paddingLeft: 12 + Math.floor(l.search(/\S/) / 2) * 12 }}>{strip(l.replace(/^\s*[-*]\s/, ""))}</div>;
        if (l.startsWith("<") || l.startsWith("|")) return null; // images and tables
        return l ? <p key={i}>{strip(l)}</p> : <div key={i} className="note-gap" />;
      })}
    </div>
  );
}

function UpdateState({ u }: { u: UpdateStatus }) {
  const v = u.latest?.version;
  switch (u.state) {
    case "checking":
      return <div className="update-state"><span className="spin" /> Checking for updates…</div>;
    case "up-to-date":
      return <div className="update-state ok"><Icon.check size={14} /> Spectra is up to date.</div>;
    case "available":
      return <div className="update-state"><Icon.download size={14} /> Spectra {v} is available{u.installed && u.latest?.size ? ` (${mb(u.latest.size)} download${u.latest.delta ? ", changes only" : ""})` : ""}.</div>;
    case "downloading":
      return (
        <div className="update-state col">
          <span>Downloading Spectra {v}… {Math.round(u.progress * 100)}%</span>
          <div className="progress wide"><i style={{ width: `${Math.round(u.progress * 100)}%` }} /></div>
        </div>
      );
    case "ready":
      return <div className="update-state ok"><Icon.check size={14} /> Spectra {v} is downloaded and ready to install.</div>;
    case "error":
      return <div className="prop-warn"><Icon.warn size={14} /> {u.error}</div>;
    default:
      return <div className="update-state dim">Not checked yet.</div>;
  }
}

export function UpdatesDialog() {
  const u = useApp((s) => s.update);
  const job = useApp((s) => s.job);
  const prefs = useApp((s) => s.prefs);
  const info = useApp((s) => s.info);
  const app = useApp.getState();
  const busy = job?.state === "running" || job?.state === "queued";
  const when = u?.checkedAt ? new Date(u.checkedAt * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : null;
  const action = !u ? null
    : u.state === "available" && u.installed ? <button className="btn primary" onClick={() => void app.downloadUpdate()}>Download</button>
    : u.state === "ready" ? <button className="btn primary" disabled={busy} title={busy ? "Processing is running: let it finish or cancel it first" : undefined}
                                    onClick={() => void app.restartToUpdate()}>Restart and Update</button>
    : null;
  return (
    <Modal title="Software Updates" width={520} footer={<>
      <button className="btn" disabled={!u || u.state === "checking" || u.state === "downloading" || u.state === "ready"} onClick={() => void app.checkUpdates()}>Check Again</button>
      <span className="fill" />
      <button className="btn" onClick={() => app.setDialog(null)}>{action ? "Later" : "Close"}</button>
      {action}
    </>}>
      <div className="prop-row"><span className="prop-k">Installed version</span><span className="prop-v mono">{u?.current ?? info?.version}</span></div>
      {when && <div className="prop-row"><span className="prop-k">Last checked</span><span className="prop-v">{when}</span></div>}
      {u ? <UpdateState u={u} /> : <div className="update-state"><span className="spin" /> Loading…</div>}
      {u?.state === "ready" && busy && <div className="prop-hint">Processing is running. Restart after it finishes, or close Spectra later: the update installs then.</div>}
      {u?.state === "available" && !u.installed && <div className="prop-hint">{u.howTo}</div>}
      {u?.latest?.notes && (u.state === "available" || u.state === "downloading" || u.state === "ready") && <Notes text={u.latest.notes} />}
      <label className="check"><input type="checkbox" checked={prefs.updates.auto} onChange={() => app.setPrefs({ updates: { auto: !prefs.updates.auto } })} /> Check for and download updates automatically</label>
    </Modal>
  );
}

const SHORTCUTS: [string, string][] = [
  ...TOOLS.map((t) => [t.key, t.label] as [string, string]),
  ["W", "Walk mode"], ["S", "Section box"], ["F / Shift+F", "Frame all / frame selection"],
  ["Num 7 / 1 / 3 / 0", "Top / front / right / three-quarter view"], ["1 2 3 4", "Splat / mesh / both / x-ray"],
  ["X, Y, Z", "Lock the next point to an axis (again to release)"], ["Shift (held)", "Lock to the nearest axis"],
  ["Enter / double-click", "Finish a path or area"], ["Backspace", "Remove the last point"], ["Esc", "Cancel / back to Navigate"],
  ["Del", "Delete the selected measurement"], ["Ctrl+Z / Ctrl+Shift+Z", "Undo / redo"], ["Ctrl+E", "Export measurements (CSV)"],
  ["Ctrl+K", "Calibrate scale"], ["Ctrl+N / Ctrl+O / Ctrl+W", "New / open / close project"], ["Ctrl+Q", "Exit Spectra"], ["Tab", "Hide or show the panels"],
  ["Left-drag / right-drag / wheel", "Orbit / pan / zoom"],
];

export function ShortcutsDialog() {
  return (
    <Modal title="Keyboard Shortcuts" width={520}>
      <div className="shortcuts">
        {SHORTCUTS.map(([k, v]) => <div key={k + v} className="prop-row"><span className="prop-k kbd">{k}</span><span className="prop-v">{v}</span></div>)}
      </div>
    </Modal>
  );
}

export function GuideDialog() {
  return (
    <Modal title="Capturing with an iPhone" width={620}>
      <div className="guide">
        <p>You need an iPhone or iPad with LiDAR (Pro models since the iPhone 12 Pro) and a scanning app that saves the raw scan: the camera images, the LiDAR depth and where the phone was for each frame. <b>Stray Scanner</b> does this and is free (App Store, open source). 3d Scanner App's "All Data" export and apps that write a nerfstudio <code>transforms.json</code> with depth work too.</p>
        <h3>Scan</h3>
        <ul>
          <li>In Stray Scanner, tap record and walk the room. Good, even light helps: turn on every lamp, avoid strong sun patches.</li>
          <li>Move slowly and keep 0.5 to 3 m from surfaces. Sweep walls from floor to ceiling, and get the floor and corners.</li>
          <li>Walk a loop and finish where you started: the phone corrects its drift when it sees the start again.</li>
          <li>Mirrors, windows and glossy black surfaces confuse LiDAR. Expect gaps there.</li>
          <li>Scan one room or a few connected rooms per project; a minute or two is plenty. Very long scans drift more.</li>
        </ul>
        <h3>Export</h3>
        <ul>
          <li>Each Stray Scanner scan is a folder (video, depth, poses). In the Files app, long-press it and choose Compress, then AirDrop or save the .zip to this computer.</li>
          <li>Then File → New Project → iPhone capture, and pick the .zip. Spectra builds the LiDAR mesh from the depth, so there is no mesh to pick.</li>
          <li>With 3d Scanner App, export "All Data" as a .zip and the model as OBJ, and pick both.</li>
        </ul>
        <h3>For the most accurate measurements</h3>
        <ul>
          <li>Measure something you know the size of, as long as possible (a door frame, a 2 m tape on the floor), and use Edit → Calibrate Scale.</li>
          <li>Use the Wall to wall tool for room sizes: it fits planes to both surfaces, which averages out scan noise.</li>
          <li>Leave "Edges" snapping on: corners snap to where the fitted walls meet, not to the rounded LiDAR corner.</li>
        </ul>
      </div>
    </Modal>
  );
}

export function AboutDialog() {
  const info = useApp((s) => s.info);
  return (
    <Modal title="About Spectra" width={440}>
      <div className="about">
        <Logo size={48} />
        <div>
          <div className="home-title">Spectra {info?.version}</div>
          <p className="dim small">{info?.installed ? "Installed copy: updates itself" : "Running from source"}</p>
          <p className="dim">Scan a space with an iPhone, view it as a Gaussian splat and measure it on the LiDAR mesh. Everything runs on this computer; nothing is uploaded.</p>
          <p className="dim small">Built on three.js, Spark, three-mesh-bvh, gsplat, COLMAP, trimesh and pywebview.</p>
        </div>
      </div>
    </Modal>
  );
}

export function Dialogs() {
  const d = useApp((s) => s.dialog);
  useEffect(() => {
    if (!d) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && useApp.getState().setDialog(null);
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [d]);
  if (d === "new") return <NewProjectDialog />;
  if (d === "calibrate") return <CalibrateDialog />;
  if (d === "prefs") return <PrefsDialog />;
  if (d === "shortcuts") return <ShortcutsDialog />;
  if (d === "guide") return <GuideDialog />;
  if (d === "about") return <AboutDialog />;
  if (d === "updates") return <UpdatesDialog />;
  return null;
}
