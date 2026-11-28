import { useEffect, useRef } from "react";
import { telemetry } from "../lib/live";
import { QUALITY, isTouchDevice } from "../lib/quality";
import { visible } from "../live/logic";
import { useLive } from "../live/store";
import { floorById, useStore } from "../state/store";
import { Alerts } from "./Alerts";
import { Compass } from "./Compass";
import { DeviceLabels } from "./DeviceLabels";
import { DeviceDetails, DevicesPanel } from "./DevicesPanel";
import { Minimap } from "./Minimap";
import { RoomLabels } from "./RoomLabels";
import { RoomsPanel } from "./RoomsPanel";
import { SettingsPanel } from "./SettingsPanel";
import { Timeline } from "./Timeline";
import { TouchControls } from "./TouchControls";

function Brackets() {
  return (
    <div className="brackets" aria-hidden>
      <i className="tl" />
      <i className="tr" />
      <i className="bl" />
      <i className="br" />
    </div>
  );
}

function Location() {
  const name = useStore((s) => s.manifest?.name);
  const room = useStore((s) => s.currentRoom);
  const floor = useStore((s) => floorById(s.manifest, s.activeFloor));
  return (
    <div className="hud-location">
      <div className="brand">
        <span className="brand-mark" />
        SPECTRA <span className="brand-scene">/ {name}</span>
      </div>
      <div className="room-name" key={room?.id ?? "none"}>{room?.name ?? "—"}</div>
      <div className="floor-name mono">{floor?.name ?? ""}</div>
    </div>
  );
}

const LINK_TEXT = { off: "no backend", connecting: "connecting", live: "live", offline: "reconnecting",
  unpaired: "not paired" } as const;

function DeviceCount() {
  const link = useLive((s) => s.link);
  const count = useLive((s) => Object.values(s.devices).filter((d) => d.online && visible(d, s.filters)).length);
  const wifi = useLive((s) => Object.values(s.devices).filter((d) => d.online && d.kind === "wifi" && visible(d, s.filters)).length);
  const togglePanel = useStore((s) => s.togglePanel);
  return (
    <button className="hud-devices" onClick={() => togglePanel("devices")} title="Devices (D)">
      <div className="device-count">
        <span className="mono num" key={count}>{link === "off" ? 0 : count}</span>
        <span className="label">devices</span>
      </div>
      {link === "live" && (
        <div className="split mono"><i className="wifi" />{wifi} Wi-Fi <i className="ble" />{count - wifi} BLE</div>
      )}
      <div className="link-state mono">
        <span className={`dot${link === "live" ? "" : link === "connecting" || link === "offline" ? " waiting" : " offline"}`} />
        {LINK_TEXT[link]}
      </div>
    </button>
  );
}

function ModeBar() {
  const viewMode = useStore((s) => s.viewMode);
  const navMode = useStore((s) => s.navMode);
  const setViewMode = useStore((s) => s.setViewMode);
  const setNavMode = useStore((s) => s.setNavMode);
  const splat = useStore((s) => s.load);
  const hasSplat = useStore((s) => !!s.manifest?.assets.splats?.length);
  const hasCollider = useStore((s) => !!s.collider);
  const pending = viewMode === "splat" && splat.splatState !== "ready";
  return (
    <div className="mode-bar">
      <div className="segmented glass" role="group" aria-label="View">
        <button className={viewMode === "mesh" ? "on" : ""} onClick={() => setViewMode("mesh")}>Mesh</button>
        <button className={viewMode === "splat" ? "on" : ""} disabled={!hasSplat || splat.splatState === "error"}
                onClick={() => setViewMode("splat")}>
          {pending ? `Loading ${Math.round(splat.splat * 100)}%` : "Realistic"}
        </button>
      </div>
      <div className="segmented glass" role="group" aria-label="Navigation">
        <button className={navMode === "orbit" ? "on" : ""} onClick={() => setNavMode("orbit")}>Orbit</button>
        <button className={navMode === "walk" ? "on" : ""} disabled={!hasCollider} onClick={() => setNavMode("walk")}>
          Walk
        </button>
      </div>
    </div>
  );
}

function FloorSelector() {
  const floors = useStore((s) => s.manifest?.floors ?? []);
  const active = useStore((s) => s.activeFloor);
  const selectFloor = useStore((s) => s.selectFloor);
  if (floors.length < 2) return null;
  return (
    <div className="floor-selector glass" role="group" aria-label="Floors">
      {[...floors].reverse().map((f) => (
        <button key={f.id} className={f.id === active ? "on" : ""} onClick={() => selectFloor(f.id)} title={f.name}>
          <span className="mono">{f.id === 0 ? "G" : f.id}</span>
        </button>
      ))}
    </div>
  );
}

function SideButtons() {
  const panel = useStore((s) => s.panel);
  const toggle = useStore((s) => s.togglePanel);
  const link = useLive((s) => s.link);
  const timelineOpen = useLive((s) => s.timeline.open);
  const openTimeline = useLive((s) => s.openTimeline);
  return (
    <div className="side-buttons">
      <button className={`icon-btn glass${panel === "devices" || panel === "device" ? " on" : ""}`}
              onClick={() => toggle("devices")} title="Devices (D)" aria-label="Devices">
        <svg viewBox="0 0 20 20"><circle cx="10" cy="10" r="2.2" /><path d="M5.2 5.2a6.8 6.8 0 0 0 0 9.6M14.8 5.2a6.8 6.8 0 0 1 0 9.6M2.8 2.8a10.2 10.2 0 0 0 0 14.4M17.2 2.8a10.2 10.2 0 0 1 0 14.4" /></svg>
      </button>
      {link !== "off" && link !== "unpaired" && (
        <button className={`icon-btn glass${timelineOpen ? " on" : ""}`} onClick={() => openTimeline(!timelineOpen)}
                title="Last 24 hours (T)" aria-label="Timeline">
          <svg viewBox="0 0 20 20"><circle cx="10" cy="10" r="7.2" /><path d="M10 5.6V10l3 2" /></svg>
        </button>
      )}
      <button className={`icon-btn glass${panel === "rooms" ? " on" : ""}`} onClick={() => toggle("rooms")}
              title="Rooms" aria-label="Rooms">
        <svg viewBox="0 0 20 20"><path d="M3 4h6v5H3zM11 4h6v12h-6zM3 11h6v5H3z" /></svg>
      </button>
      <button className={`icon-btn glass${panel === "settings" ? " on" : ""}`} onClick={() => toggle("settings")}
              title="Display settings" aria-label="Display settings">
        <svg viewBox="0 0 20 20"><path d="M3 6h9M15 6h2M3 14h3M9 14h8" /><circle cx="13.5" cy="6" r="1.6" />
          <circle cx="7.5" cy="14" r="1.6" /></svg>
      </button>
    </div>
  );
}

function Readout() {
  const el = useRef<HTMLSpanElement>(null);
  const quality = useStore((s) => s.quality);
  useEffect(() => {
    const id = setInterval(() => {
      if (el.current) {
        el.current.textContent = `${telemetry.fps.toFixed(0)} FPS  ${telemetry.x.toFixed(1)}, ${telemetry.z.toFixed(1)}`;
      }
    }, 500);
    return () => clearInterval(id);
  }, []);
  return (
    <div className="readout mono">
      <span ref={el} /> <span className="dim">{QUALITY[quality].label.toUpperCase()}</span>
    </div>
  );
}

function Hints() {
  const navMode = useStore((s) => s.navMode);
  const locked = useStore((s) => s.pointerLocked);
  const drawing = useStore((s) => s.editor.drawing);
  if (isTouchDevice()) return null;
  let text: string;
  if (drawing) text = "Click to place corners  ·  click the first corner to close  ·  Backspace undo  ·  Esc cancel";
  else if (navMode === "walk") {
    text = locked ? "WASD move  ·  Shift run  ·  Esc release mouse  ·  R realistic  ·  O orbit"
                  : "Click to look around  ·  WASD move  ·  R realistic  ·  O orbit";
  } else text = "Drag orbit  ·  Drag a device to pin it  ·  R realistic  ·  O walk  ·  D devices  ·  T timeline";
  return <div className="hints mono">{text}</div>;
}

function Crosshair() {
  const navMode = useStore((s) => s.navMode);
  return navMode === "walk" ? <div className="crosshair" /> : null;
}

function PlacingHint() {
  const placing = useLive((s) => s.placing);
  const name = useLive((s) => (s.placing?.kind === "device" ? s.devices[s.placing.id]?.name : s.placing ? s.nodes[s.placing.id]?.name : null));
  if (!placing) return null;
  return (
    <div className="placing-hint glass mono">
      Click the floor to place <b>{name}</b> · switch floors with 1-9 · Esc cancels
    </div>
  );
}

function HistoryBanner() {
  const t = useLive((s) => s.timeline.t);
  if (t === null) return null;
  return <div className="history-banner mono">REPLAY · {new Date(t * 1000).toLocaleTimeString()}</div>;
}

export function Hud() {
  const touch = isTouchDevice();
  const navMode = useStore((s) => s.navMode);
  const realistic = useStore((s) => s.viewMode === "splat");
  const replay = useLive((s) => s.timeline.t !== null);
  const timelineOpen = useLive((s) => s.timeline.open);
  const live = useLive((s) => s.link === "live" || s.link === "offline");
  return (
    <div className={`hud${touch ? " is-touch" : ""}${realistic ? " realistic" : ""}${replay ? " replay" : ""}${
      timelineOpen ? " timeline-open" : ""}${live ? " has-devices" : ""}`}>
      <RoomLabels />
      <DeviceLabels />
      <Brackets />
      <Location />
      <Compass />
      <DeviceCount />
      <ModeBar />
      <FloorSelector />
      <SideButtons />
      <Minimap />
      <Readout />
      <Hints />
      <Crosshair />
      {touch && navMode === "walk" && <TouchControls />}
      <SettingsPanel />
      <RoomsPanel />
      <DevicesPanel />
      <DeviceDetails />
      <Timeline />
      <Alerts />
      <PlacingHint />
      <HistoryBanner />
    </div>
  );
}
