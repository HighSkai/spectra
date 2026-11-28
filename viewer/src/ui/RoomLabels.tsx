/** Room name tags pinned to each room's centre (orbit mode), projected every frame. */
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { view } from "../lib/live";
import { polygonCentroid } from "../lib/rooms";
import { floorById, useStore } from "../state/store";

const _v = new THREE.Vector3();

export function RoomLabels() {
  const manifest = useStore((s) => s.manifest);
  const activeFloor = useStore((s) => s.activeFloor);
  const navMode = useStore((s) => s.navMode);
  const drawing = useStore((s) => s.editor.drawing);
  const hovered = useStore((s) => s.hoveredRoom);
  const current = useStore((s) => s.currentRoom?.id);
  const setHovered = useStore((s) => s.setHoveredRoom);
  const requestFocus = useStore((s) => s.requestFocus);
  const refs = useRef(new Map<string, HTMLButtonElement>());

  const floor = floorById(manifest, activeFloor);
  const labels = useMemo(
    () =>
      (manifest?.rooms ?? [])
        .filter((r) => r.floor === activeFloor)
        .map((r) => ({ room: r, at: polygonCentroid(r.polygon) })),
    [manifest, activeFloor],
  );
  const show = navMode === "orbit" && !drawing && !!floor;

  useEffect(() => {
    if (!show || !floor) return;
    let raf = 0;
    const tick = () => {
      const cam = view.camera;
      if (cam) {
        for (const { room, at } of labels) {
          const el = refs.current.get(room.id);
          if (!el) continue;
          _v.set(at[0], floor.elevation + 0.15, at[1]).project(cam);
          const visible = _v.z < 1 && Math.abs(_v.x) < 1.1 && Math.abs(_v.y) < 1.1;
          el.style.opacity = visible ? "" : "0";
          el.style.transform = `translate(-50%, -50%) translate(${((_v.x + 1) / 2) * view.width}px, ${
            ((1 - _v.y) / 2) * view.height}px)`;
        }
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [show, labels, floor]);

  if (!show) return null;
  return (
    <div className="room-labels">
      {labels.map(({ room }) => (
        <button
          key={room.id}
          ref={(el) => {
            if (el) refs.current.set(room.id, el);
            else refs.current.delete(room.id);
          }}
          className={`room-label${hovered === room.id ? " is-hover" : ""}${current === room.id ? " is-current" : ""}`}
          onPointerEnter={() => setHovered(room.id)}
          onPointerLeave={() => setHovered(null)}
          onClick={() => requestFocus(room)}
        >
          {room.name}
        </button>
      ))}
    </div>
  );
}
