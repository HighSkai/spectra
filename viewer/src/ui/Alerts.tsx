/** "New device" alerts: a card slides down under the compass with a scan sweep; click it to open the device. */
import { useEffect } from "react";
import { useLive } from "../live/store";
import { openDevice } from "./DevicesPanel";

const SHOW_MS = 9000;

export function Alerts() {
  const alerts = useLive((s) => s.alerts);
  const dismiss = useLive((s) => s.dismissAlert);
  useEffect(() => {
    if (!alerts.length) return;
    const oldest = alerts[0];
    const t = setTimeout(() => dismiss(oldest.key), Math.max(SHOW_MS - (Date.now() - oldest.at), 200));
    return () => clearTimeout(t);
  }, [alerts, dismiss]);
  return (
    <div className="alerts" aria-live="polite">
      {alerts.map((a) => {
        const d = a.device;
        const sub = [d.vendor ?? (d.identity === "private" ? "private address" : null), d.ip,
          d.position?.roomName].filter(Boolean).join(" · ");
        return (
          <button key={a.key} className={`alert glass ${d.kind}`} onClick={() => { openDevice(d.id); dismiss(a.key); }}>
            <span className="alert-sweep" />
            <span className="alert-kicker mono">New {d.kind === "ble" ? "Bluetooth" : "Wi-Fi"} device</span>
            <span className="alert-name">{d.name}</span>
            {sub && <span className="alert-sub mono">{sub}</span>}
          </button>
        );
      })}
    </div>
  );
}
