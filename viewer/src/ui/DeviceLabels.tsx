/** Name tags for the hovered, selected and just-arrived devices, projected from their markers every frame. */
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { markerPositions, view } from "../lib/live";
import { useLive } from "../live/store";
import { openDevice } from "./DevicesPanel";

const _v = new THREE.Vector3();
const NEW_MS = 9000;

export function DeviceLabels() {
  const hovered = useLive((s) => s.hovered);
  const selected = useLive((s) => s.selected);
  const births = useLive((s) => s.births);
  const devices = useLive((s) => s.devices);
  const refs = useRef(new Map<string, HTMLButtonElement>());
  const now = performance.now();
  const ids = useMemo(() => {
    const set = new Set<string>();
    if (hovered) set.add(hovered);
    if (selected) set.add(selected);
    for (const [id, t] of Object.entries(births)) if (now - t < NEW_MS) set.add(id);
    return [...set].filter((id) => devices[id]);
  }, [hovered, selected, births, devices, now]);

  useEffect(() => {
    let raf = 0;
    const tick = () => {
      const cam = view.camera;
      for (const id of ids) {
        const el = refs.current.get(id);
        const p = markerPositions.get(id);
        if (!el) continue;
        if (!cam || !p) {
          el.style.opacity = "0";
          continue;
        }
        _v.set(p.x, p.y, p.z).project(cam);
        const ok = _v.z < 1 && Math.abs(_v.x) < 1.05 && Math.abs(_v.y) < 1.05;
        el.style.opacity = ok ? "" : "0";
        el.style.transform = `translate(-50%, -100%) translate(${((_v.x + 1) / 2) * view.width}px, ${
          ((1 - _v.y) / 2) * view.height - 22}px)`;
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [ids]);

  return (
    <div className="device-labels">
      {ids.map((id) => {
        const d = devices[id];
        return (
          <button key={id} ref={(el) => { if (el) refs.current.set(id, el); else refs.current.delete(id); }}
                  className={`device-label ${d.kind}${id === selected ? " is-selected" : ""}`} onClick={() => openDevice(id)}>
            {d.name}
            {d.position?.roomName && <span className="mono">{d.position.roomName}</span>}
          </button>
        );
      })}
    </div>
  );
}
