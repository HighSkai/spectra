/** The device list (with ESPresense nodes) and the details panel. Both slide in from the right. */
import { useEffect, useMemo, useState } from "react";
import { api } from "../live/api";
import { ago, METHOD_LABEL, visible } from "../live/logic";
import { useLive } from "../live/store";
import type { Device, History, NodeInfo } from "../live/types";
import { useStore } from "../state/store";
import { SignalChart } from "./SignalChart";

const KIND_LABEL = { wifi: "Wi-Fi", ble: "Bluetooth" } as const;
const SOURCE_LABEL: Record<string, string> = {
  arp: "ARP", dhcp: "DHCP", mdns: "mDNS", ssdp: "SSDP", netpulse: "NetPulse", sinkhole: "Sinkhole",
  espresense: "ESPresense",
};

function focusDevice(d: Device) {
  const p = d.position;
  if (p) useStore.getState().requestFocusAt(p.x, p.z, p.floor ?? useStore.getState().activeFloor, 2.6);
}

export function openDevice(id: string) {
  const live = useLive.getState();
  live.select(id);
  useStore.getState().setPanel("device");
  const d = live.devices[id];
  if (d && useStore.getState().navMode === "orbit") focusDevice(d);
}

function Row({ d }: { d: Device }) {
  const hovered = useLive((s) => s.hovered === d.id);
  const sub = [d.vendor ?? (d.identity === "private" ? "private address" : null), d.kind === "wifi" ? d.ip :
    d.rssi != null ? `${Math.round(d.rssi)} dBm` : null].filter(Boolean).join(" · ");
  return (
    <button className={`device-row ${d.kind}${d.online ? "" : " offline"}${hovered ? " is-hover" : ""}`}
            onClick={() => openDevice(d.id)} onPointerEnter={() => useLive.getState().hover(d.id)}
            onPointerLeave={() => useLive.getState().hover(null)}>
      <i className="kind-dot" />
      <span className="device-main">
        <span className="device-name">{d.name}{d.identity === "fingerprint" && <em className="tag">unverified</em>}
          {d.blocked && <em className="tag danger">blocked</em>}</span>
        <span className="device-sub mono">{sub || " "}</span>
      </span>
      <span className="device-when mono">{d.online ? (d.activity > 0.05 ? "active" : "idle") : ago(d.lastSeen)}</span>
    </button>
  );
}

function NodeRow({ n }: { n: NodeInfo }) {
  const placing = useLive((s) => s.placing?.kind === "node" && s.placing.id === n.id);
  const cal = n.calibration;
  return (
    <div className="node-row">
      <div className="node-head">
        <i className={`dot${n.online ? " violet" : " offline"}`} />
        <span className="device-name">{n.name}</span>
        <button className="ghost small" onClick={() => useLive.getState().startPlacing(placing ? null : { kind: "node", id: n.id })}>
          {placing ? "Cancel" : n.position ? "Move" : "Place"}
        </button>
      </div>
      <div className="device-sub mono">
        {n.position ? `x ${n.position.x.toFixed(1)}  z ${n.position.z.toFixed(1)}  floor ${n.position.floor ?? "-"}` :
          "not placed: click Place, then the floor"}
      </div>
      <div className="device-sub mono">
        {[n.ip, n.firmware, cal ? `calibrated: ${cal.offset >= 0 ? "+" : ""}${cal.offset.toFixed(1)} dB, n=${cal.exponent.toFixed(2)} (${cal.samples} samples)` :
          "uncalibrated: pin a still BLE device to calibrate"].filter(Boolean).join(" · ")}
      </div>
    </div>
  );
}

export function DevicesPanel() {
  const open = useStore((s) => s.panel === "devices");
  const setPanel = useStore((s) => s.setPanel);
  const devices = useLive((s) => s.devices);
  const nodes = useLive((s) => s.nodes);
  const filters = useLive((s) => s.filters);
  const setFilters = useLive((s) => s.setFilters);
  const link = useLive((s) => s.link);
  const learning = useLive((s) => s.learning);
  const [tab, setTab] = useState<"devices" | "nodes">("devices");

  const groups = useMemo(() => {
    const list = Object.values(devices).filter((d) => visible(d, filters));
    list.sort((a, b) => Number(b.online) - Number(a.online) || a.name.localeCompare(b.name));
    const out = new Map<string, Device[]>();
    for (const d of list) {
      const key = !d.position ? "Not placed yet" : d.position.roomName ?? (d.position.outside ? "Outside" : "Elsewhere");
      out.set(key, [...(out.get(key) ?? []), d]);
    }
    return [...out.entries()].sort(([a], [b]) => (a === "Not placed yet" ? -1 : b === "Not placed yet" ? 1 : a.localeCompare(b)));
  }, [devices, filters]);
  const online = Object.values(devices).filter((d) => d.online && visible(d, filters)).length;

  return (
    <aside className={`panel glass right devices-panel${open ? " open" : ""}`} aria-hidden={!open}>
      <header>
        <h2>Devices <span className="mono count">{online} online</span></h2>
        <button className="close" onClick={() => setPanel(null)} aria-label="Close">×</button>
      </header>
      {link === "off" && <p className="message">No backend: start <span className="mono">spectra-server</span> to see devices.</p>}
      {link === "offline" && <p className="message">Lost the backend; reconnecting…</p>}
      {learning && <p className="message">Learning your network: new-device alerts start in a few minutes.</p>}
      <div className="tabs">
        <button className={tab === "devices" ? "on" : ""} onClick={() => setTab("devices")}>Devices</button>
        <button className={tab === "nodes" ? "on" : ""} onClick={() => setTab("nodes")}>Nodes · {Object.keys(nodes).length}</button>
      </div>
      {tab === "devices" ? (
        <>
          <input className="text" placeholder="Search name, vendor, IP, room" value={filters.query}
                 onChange={(e) => setFilters({ query: e.target.value })} />
          <div className="chips">
            {(["all", "wifi", "ble"] as const).map((k) => (
              <button key={k} className={`chip ${k}${filters.kind === k ? " on" : ""}`} onClick={() => setFilters({ kind: k })}>
                {k === "all" ? "All" : KIND_LABEL[k]}
              </button>
            ))}
          </div>
          <div className="chips">
            <label className="check"><input type="checkbox" checked={filters.showUnidentified}
              onChange={(e) => setFilters({ showUnidentified: e.target.checked })} />unidentified</label>
            <label className="check"><input type="checkbox" checked={filters.showOutside}
              onChange={(e) => setFilters({ showOutside: e.target.checked })} />outside</label>
            <label className="check"><input type="checkbox" checked={filters.showHidden}
              onChange={(e) => setFilters({ showHidden: e.target.checked })} />hidden</label>
          </div>
          <div className="device-list">
            {groups.map(([room, list]) => (
              <section key={room}>
                <div className="group-title mono">{room} <span>{list.length}</span></div>
                {list.map((d) => <Row key={d.id} d={d} />)}
              </section>
            ))}
            {groups.length === 0 && link === "live" && <p className="message">Nothing matches.</p>}
          </div>
        </>
      ) : (
        <div className="device-list">
          {Object.values(nodes).map((n) => <NodeRow key={n.id} n={n} />)}
          {Object.keys(nodes).length === 0 && (
            <p className="message">No ESPresense nodes yet. Flash ESPresense, point it at Mosquitto on the EliteBook, and
              each node shows up here by its room name.</p>
          )}
        </div>
      )}
    </aside>
  );
}

function Confirm({ label, confirm, onConfirm, className = "", disabled, title }: {
  label: string; confirm: string; onConfirm: () => void; className?: string; disabled?: boolean; title?: string;
}) {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const t = setTimeout(() => setArmed(false), 4000);
    return () => clearTimeout(t);
  }, [armed]);
  return (
    <button className={`ghost ${className}${armed ? " armed" : ""}`} disabled={disabled} title={title}
            onClick={() => (armed ? (setArmed(false), onConfirm()) : setArmed(true))}>
      {armed ? confirm : label}
    </button>
  );
}

export function DeviceDetails() {
  const open = useStore((s) => s.panel === "device");
  const setPanel = useStore((s) => s.setPanel);
  const id = useLive((s) => s.selected);
  const d = useLive((s) => (s.selected ? s.devices[s.selected] : undefined));
  const nodes = useLive((s) => s.nodes);
  const devices = useLive((s) => s.devices);
  const features = useLive((s) => s.features);
  const placing = useLive((s) => s.placing?.kind === "device" && s.placing.id === id);
  const [history, setHistory] = useState<History | null>(null);
  const [hours, setHours] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");

  useEffect(() => {
    setName(d?.customName ?? "");
    setError(null);
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!open || !id) return;
    let alive = true;
    const load = () => api.history(id, hours).then((h) => alive && setHistory(h)).catch(() => undefined);
    setHistory(null);
    load();
    const t = setInterval(load, 15000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [open, id, hours]);

  const nodeNames = useMemo(() => Object.fromEntries(Object.values(nodes).map((n) => [n.id, n.name])), [nodes]);
  const act = (p: Promise<Device | void>) =>
    p.then((r) => r && useLive.getState().upsert(r)).then(() => setError(null)).catch((e: Error) => setError(e.message));

  const close = () => {
    setPanel(null);
    useLive.getState().select(null);
  };
  const back = () => {
    setPanel("devices");
    useLive.getState().select(null);
  };
  if (!d) {
    return <aside className={`panel glass right${open ? " open" : ""}`} aria-hidden={!open}>
      <header><h2>Device</h2><button className="close" onClick={close} aria-label="Close">×</button></header>
      <p className="message">This device is gone.</p>
    </aside>;
  }
  const p = d.position;
  const linkable = Object.values(devices).filter((o) => o.id !== d.id && o.kind !== d.kind && o.identity !== "fingerprint");
  const canBlock = d.kind === "wifi" && !!d.ip;
  const blockTitle = !features?.sinkholeConfigured ? "Set SPECTRA_SINKHOLE_URL on the backend" :
    !features.sinkhole ? "Sinkhole isn't connected right now" : undefined;

  return (
    <aside className={`panel glass right details ${d.kind}${open ? " open" : ""}`} aria-hidden={!open}>
      <header>
        <button className="back" onClick={back} aria-label="Back to the device list">‹ Devices</button>
        <button className="close" onClick={close} aria-label="Close">×</button>
      </header>
      <section>
        <input className="title-input" value={name || d.name} placeholder={d.name} maxLength={64}
               onChange={(e) => setName(e.target.value)}
               onBlur={() => (name.trim() || null) !== d.customName && act(api.patchDevice(d.id, { name: name.trim() || null }))}
               onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} aria-label="Device name" />
        <div className="badges">
          <span className={`badge ${d.kind}`}>{KIND_LABEL[d.kind]}</span>
          {d.identity === "fingerprint" && <span className="badge warn">unverified identity</span>}
          {d.identity === "private" && <span className="badge">private address</span>}
          {d.blocked && <span className="badge danger">blocked in Sinkhole</span>}
          <span className="badge mono">{d.category}</span>
        </div>
        <div className="status-line mono">
          <i className={`dot${d.online ? (d.kind === "ble" ? " violet" : "") : " offline"}`} />
          {d.online ? (d.activity > 0.05 ? "active" : "idle") : `offline · last seen ${ago(d.lastSeen)}`}
          {p && <> · {p.roomName ?? (p.outside ? "outside" : "no room")} · {METHOD_LABEL[p.method] ?? p.method}
            {p.method !== "pin" && ` ±${p.accuracy.toFixed(1)} m`}</>}
        </div>
        {d.fingerprint && d.identity === "fingerprint" && <p className="hint">{d.fingerprint.hint}</p>}
      </section>
      <section>
        <div className="field-label">{d.kind === "ble" ? "Signal" : "Activity"}
          <span className="seg-mini">{[1, 6, 24].map((h) => (
            <button key={h} className={hours === h ? "on" : ""} onClick={() => setHours(h)}>{h}h</button>))}</span>
        </div>
        <SignalChart history={history} kind={d.kind} hours={hours} nodeNames={nodeNames} />
      </section>
      <section>
        <div className="seg-owner">
          {(["mine", "guest", "unknown"] as const).map((o) => (
            <button key={o} className={d.owner === o ? "on" : ""} onClick={() => act(api.patchDevice(d.id, { owner: o }))}>
              {o === "mine" ? "Mine" : o === "guest" ? "Guest" : "Unknown"}
            </button>
          ))}
        </div>
      </section>
      <section className="kv mono">
        {d.vendor && <div><span>Vendor</span><span>{d.vendor}</span></div>}
        {d.model && <div><span>Model</span><span>{d.model}</span></div>}
        {d.ip && <div><span>IP</span><span>{d.ip}</span></div>}
        {d.mac && <div><span>{d.kind === "ble" ? "Last address" : "MAC"}</span><span>{d.mac}</span></div>}
        {d.kind === "ble" && d.macs.length > 1 && <div><span>Addresses seen</span><span>{d.macs.length}</span></div>}
        <div><span>First seen</span><span>{new Date(d.firstSeen * 1000).toLocaleString()}</span></div>
        <div><span>Last seen</span><span>{d.lastSeen ? ago(d.lastSeen) : "never"}</span></div>
        {d.rssi != null && <div><span>Strongest</span><span>{Math.round(d.rssi)} dBm</span></div>}
        {d.netpulse && <div><span>NetPulse</span><span className={`np ${d.netpulse.status}`}>{d.netpulse.status} · {ago(d.netpulse.at)}</span></div>}
        <div className="sources"><span>Seen by</span><span>{d.sources.map((s) => <em key={s}>{SOURCE_LABEL[s] ?? s}</em>)}</span></div>
        {d.services.length > 0 && <div><span>Services</span><span>{d.services.map((s) => s.replace(/^_/, "")).join(" ")}</span></div>}
      </section>
      <section className="actions">
        <div className="row">
          {d.pin ? (
            <button className="ghost" onClick={() => act(api.unpin(d.id))}>Unpin</button>
          ) : (
            <button className={`ghost${placing ? " armed" : ""}`}
                    onClick={() => useLive.getState().startPlacing(placing ? null : { kind: "device", id: d.id })}>
              {placing ? "Click the floor…" : "Pin on map"}
            </button>
          )}
          {canBlock && (d.blocked ? (
            <button className="ghost" onClick={() => act(api.unblock(d.id))}>Unblock</button>
          ) : (
            <Confirm label="Block in Sinkhole" confirm="Confirm block" className="danger" disabled={!features?.sinkhole}
                     title={blockTitle} onConfirm={() => act(api.block(d.id))} />
          ))}
        </div>
        {d.pin === null && d.kind === "ble" && <p className="hint">Pinning a Bluetooth device says it sits still there; its
          signal then calibrates the nodes that hear it.</p>}
        {d.pin === null && d.kind === "wifi" && !p && <p className="hint">Wi-Fi devices have no position of their own: pin
          it, link it to its Bluetooth twin, or name it after its room.</p>}
        <label className="field-label link-label" htmlFor="link">Follows</label>
        <select id="link" className="text" value={d.linkId ?? ""} onChange={(e) => act(api.patchDevice(d.id, { linkId: e.target.value || null }))}>
          <option value="">nothing (its own position)</option>
          {linkable.map((o) => <option key={o.id} value={o.id}>{o.name} ({KIND_LABEL[o.kind]})</option>)}
        </select>
        <div className="row">
          <button className="ghost" onClick={() => act(api.patchDevice(d.id, { hidden: !d.hidden }))}>{d.hidden ? "Show" : "Hide"}</button>
          <Confirm label="Forget" confirm="Forget + history?" className="danger"
                   onConfirm={() => act(api.forget(d.id)).then(back)} />
        </div>
        {error && <p className="message error">{error}</p>}
      </section>
    </aside>
  );
}
