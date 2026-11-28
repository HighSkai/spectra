import { useEffect, useRef } from "react";
import { telemetry } from "../lib/live";

const LABELS: Record<number, string> = { 0: "N", 45: "NE", 90: "E", 135: "SE", 180: "S", 225: "SW", 270: "W", 315: "NW" };
const PX_PER_DEG = 3;

/** Heading tape: ticks scroll under a fixed centre mark. Updated per frame without React renders. */
export function Compass() {
  const tape = useRef<HTMLDivElement>(null);
  const value = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    let raf = 0;
    let last = -1;
    const tick = () => {
      const h = telemetry.heading;
      if (Math.abs(h - last) > 0.05) {
        last = h;
        if (tape.current) tape.current.style.transform = `translateX(${-h * PX_PER_DEG}px)`;
        if (value.current) value.current.textContent = `${Math.round(h) % 360}`.padStart(3, "0");
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);

  const ticks = [];
  for (let d = -180; d <= 540; d += 15) {
    const n = ((d % 360) + 360) % 360;
    const label = LABELS[n];
    ticks.push(
      <div key={d} className={`compass-tick${label ? " major" : ""}${n === 0 ? " north" : ""}`}
           style={{ left: d * PX_PER_DEG }}>
        {label && <span>{label}</span>}
      </div>,
    );
  }
  return (
    <div className="compass" aria-label="Compass">
      <div className="compass-window">
        <div className="compass-tape" ref={tape}>{ticks}</div>
      </div>
      <div className="compass-caret" />
      <span className="compass-value mono" ref={value}>000</span>
    </div>
  );
}
