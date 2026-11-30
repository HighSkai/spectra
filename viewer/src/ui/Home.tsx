/** Start screen: recent projects, new project, the demo. */
import { useEffect, useState } from "react";
import { api, type ProjectSummary } from "../api";
import { cmd } from "../commands";
import { useApp } from "../state/app";
import { Icon, Logo } from "./Icons";

function when(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const days = Math.floor((Date.now() - d.getTime()) / 86_400_000);
  if (days < 1) return `Today ${d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
  if (days < 2) return "Yesterday";
  if (days < 7) return `${days} days ago`;
  return d.toLocaleDateString();
}

function Card({ p }: { p: ProjectSummary }) {
  const job = useApp((s) => s.job);
  const [menu, setMenu] = useState(false);
  const app = useApp.getState();
  const status = !p.ready ? "Processing needed" : p.hasSplat ? "Splat + mesh" : "Mesh only";
  return (
    <div className="card" onClick={() => cmd.open(p.id)} onContextMenu={(e) => {
      e.preventDefault();
      setMenu(true);
    }}>
      <div className="card-thumb">
        {p.thumbnail ? <img src={`/p/${encodeURIComponent(p.id)}/thumbnail.jpg?${p.modified ?? ""}`} alt="" /> : <Icon.mesh size={40} />}
        {job?.project === p.id && (job.state === "running" || job.state === "queued") && <span className="card-badge">Processing</span>}
      </div>
      <div className="card-info">
        <div className="card-name" title={p.name}>{p.name}</div>
        <div className="card-meta">{p.kindTitle} · {status}</div>
        <div className="card-meta">{when(p.modified ?? p.created)}{p.measurements ? ` · ${p.measurements} measurement${p.measurements === 1 ? "" : "s"}` : ""}</div>
      </div>
      <button className="card-more icon-btn" title="More" onClick={(e) => {
        e.stopPropagation();
        setMenu(!menu);
      }}><Icon.more size={16} /></button>
      {menu && (
        <div className="menu-pop card-menu" onClick={(e) => e.stopPropagation()} onMouseLeave={() => setMenu(false)}>
          <button className="menu-item" onClick={() => {
            setMenu(false);
            const name = prompt("Rename project", p.name);
            if (name) void api.rename(p.id, name).then(() => app.refreshProjects());
          }}><span className="menu-check" /><span className="menu-label">Rename…</span></button>
          <button className="menu-item" onClick={() => {
            setMenu(false);
            void api.reveal(p.id);
          }}><span className="menu-check" /><span className="menu-label">Show in Explorer</span></button>
          <div className="menu-sep" />
          <button className="menu-item" onClick={() => {
            setMenu(false);
            if (confirm(`Move "${p.name}" to the trash folder?\n\nIt goes to ${"Spectra\\.trash"} inside your projects folder, so you can still recover it.`)) {
              void api.trash(p.id).then(() => app.refreshProjects()).catch((e) => app.toast(e.message, "error"));
            }
          }}><span className="menu-check" /><span className="menu-label">Move to Trash</span></button>
        </div>
      )}
    </div>
  );
}

export function Home() {
  const projects = useApp((s) => s.projects);
  const info = useApp((s) => s.info);
  const error = useApp((s) => s.error);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    void useApp.getState().refreshProjects().catch(() => undefined);
  }, []);
  const demo = projects.find((p) => p.id === "demo-house");

  const openDemo = async () => {
    if (demo) return cmd.open(demo.id);
    setBusy(true);
    try {
      const { project } = await api.create({ name: "Demo house", kind: "demo" });
      await useApp.getState().openProject(project.id);
    } catch (e) {
      useApp.getState().toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="home">
      <aside className="home-side">
        <div className="home-brand"><Logo size={36} /><div><div className="home-title">Spectra</div><div className="home-ver">{info ? `Version ${info.version}` : ""}</div></div></div>
        <button className="btn primary big" onClick={cmd.newProject}><Icon.plus size={16} /> New project…</button>
        <button className="btn big" onClick={() => void openDemo()} disabled={busy}><Icon.home size={16} /> {busy ? "Building demo…" : demo ? "Open the demo house" : "Try the demo house"}</button>
        <div className="home-links">
          <button className="link" onClick={() => useApp.getState().setDialog("guide")}>How to capture with an iPhone</button>
          <button className="link" onClick={() => useApp.getState().setDialog("shortcuts")}>Keyboard shortcuts</button>
        </div>
        <div className="home-foot">
          <div>Projects folder</div>
          <div className="mono small">{info?.projectsRoot}</div>
          {info && !info.training.ready && <div className="home-warn"><Icon.warn size={14} /> {info.training.reason}</div>}
        </div>
      </aside>
      <main className="home-main">
        <h1>Recent</h1>
        {error && <div className="prop-warn">Can't reach the Spectra server: {error}</div>}
        {!projects.length ? (
          <div className="home-empty">
            <Icon.phone size={48} />
            <p>Scan a room with your iPhone, then create a project from the export.</p>
            <p className="dim">Spectra builds a Gaussian splat you can walk through and a LiDAR mesh you can measure on, all on this computer.</p>
          </div>
        ) : (
          <div className="cards">{projects.map((p) => <Card key={p.id} p={p} />)}</div>
        )}
      </main>
    </div>
  );
}
