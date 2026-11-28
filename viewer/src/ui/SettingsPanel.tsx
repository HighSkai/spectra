import { QUALITY, QUALITY_LEVELS, dprFor } from "../lib/quality";
import { useLive } from "../live/store";
import { useStore } from "../state/store";

const SOURCE_NAMES: Record<string, string> = {
  network: "Home network", arp: "ARP", dhcp: "DHCP broadcasts", mdns: "mDNS", ssdp: "SSDP", mqtt: "ESPresense (MQTT)",
  netpulse: "NetPulse", sinkhole: "Sinkhole", sim: "Simulator",
};

function Sources() {
  const link = useLive((s) => s.link);
  const status = useLive((s) => s.status);
  const showNodes = useLive((s) => s.showNodes);
  if (link === "off") {
    return <section><div className="field-label">Backend</div>
      <p className="message">Not connected. Run the backend and open the viewer through it (or start Vite with
        SPECTRA_BACKEND) to see live devices.</p></section>;
  }
  return (
    <section>
      <div className="field-label">Backend <span className="mono value">{link}</span></div>
      <div className="sources-list">
        {Object.entries(status).sort(([a], [b]) => a.localeCompare(b)).map(([k, v]) => (
          <div key={k} className="source" title={v.detail}>
            <i className={`dot ${v.state}`} /><span>{SOURCE_NAMES[k] ?? k}</span>
            <span className="mono">{v.detail}</span>
          </div>
        ))}
      </div>
      <label className="toggle">
        <input type="checkbox" checked={showNodes} onChange={(e) => useLive.setState({ showNodes: e.target.checked })} />
        <span>Show ESPresense nodes on the map</span>
      </label>
    </section>
  );
}

function bytes(n: number) {
  return n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${(n / 1e3).toFixed(0)} KB`;
}

export function SettingsPanel() {
  const open = useStore((s) => s.panel === "settings");
  const quality = useStore((s) => s.quality);
  const auto = useStore((s) => s.autoQuality);
  const setQuality = useStore((s) => s.setQuality);
  const setAuto = useStore((s) => s.setAutoQuality);
  const setPanel = useStore((s) => s.setPanel);
  const manifest = useStore((s) => s.manifest);
  const q = QUALITY[quality];
  const tier = manifest?.assets.splats?.find((t) => t.id === q.splatTier) ?? manifest?.assets.splats?.[0];
  const index = QUALITY_LEVELS.indexOf(quality);

  return (
    <aside className={`panel glass right${open ? " open" : ""}`} aria-hidden={!open}>
      <header>
        <h2>Display</h2>
        <button className="close" onClick={() => setPanel(null)} aria-label="Close">×</button>
      </header>
      <section>
        <label className="field-label" htmlFor="quality">Quality <span className="mono value">{q.label}</span></label>
        <input id="quality" type="range" min={0} max={QUALITY_LEVELS.length - 1} step={1} value={index}
               onChange={(e) => setQuality(QUALITY_LEVELS[Number(e.target.value)], false)} />
        <div className="ticks mono">{QUALITY_LEVELS.map((l) => <span key={l}>{QUALITY[l].label}</span>)}</div>
        <label className="toggle">
          <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} />
          <span>Lower automatically when the frame rate drops</span>
        </label>
      </section>
      <section className="kv mono">
        <div><span>Resolution</span><span>{dprFor(quality, window.devicePixelRatio || 1).toFixed(2)}× px</span></div>
        <div><span>Splats</span><span>{tier ? `${(tier.count / 1e3).toFixed(0)}k · SH ${tier.shDegree} · ${bytes(tier.bytes)}` : "none"}</span></div>
        <div><span>Bloom</span><span>{q.bloom ? "on" : "off"}</span></div>
        <div><span>Anti-aliasing</span><span>{q.smaa ? "SMAA" : "off"}</span></div>
      </section>
      <Sources />
      {manifest?.alignment && (
        <section className="kv mono">
          <div><span>Alignment</span><span>{manifest.alignment.method}</span></div>
          {manifest.alignment.rmse_m !== undefined && (
            <div><span>Fit (rmse)</span><span>{(manifest.alignment.rmse_m * 100).toFixed(1)} cm</span></div>
          )}
        </section>
      )}
    </aside>
  );
}
