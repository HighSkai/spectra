/** Top-down floor plan of the active floor (sliced from the collision mesh) with rooms and the viewer. */
import { useEffect, useRef } from "react";
import { telemetry } from "../lib/live";
import { COLORS, visible } from "../live/logic";
import { useLive } from "../live/store";
import { pointInPolygon } from "../lib/rooms";
import { useStore } from "../state/store";

const SIZE = 184;
const PAD = 12;

export function Minimap() {
  const canvas = useRef<HTMLCanvasElement>(null);
  const manifest = useStore((s) => s.manifest);
  const activeFloor = useStore((s) => s.activeFloor);
  const plans = useStore((s) => s.floorPlans);
  const navMode = useStore((s) => s.navMode);
  const hovered = useStore((s) => s.hoveredRoom);
  const currentRoom = useStore((s) => s.currentRoom?.id);

  useEffect(() => {
    const cv = canvas.current;
    const b = manifest?.bounds;
    if (!cv || !b) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    cv.width = SIZE * dpr;
    cv.height = SIZE * dpr;
    const ctx = cv.getContext("2d")!;
    const w = b.max[0] - b.min[0];
    const d = b.max[2] - b.min[2];
    const scale = (SIZE - PAD * 2) / Math.max(w, d);
    const ox = (SIZE - w * scale) / 2;
    const oz = (SIZE - d * scale) / 2;
    const toX = (x: number) => ox + (x - b.min[0]) * scale;
    const toY = (z: number) => oz + (z - b.min[2]) * scale;
    const rooms = manifest!.rooms.filter((r) => r.floor === activeFloor);
    const plan = plans[activeFloor];
    let raf = 0;

    const draw = () => {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, SIZE, SIZE);
      for (const r of rooms) {
        ctx.beginPath();
        r.polygon.forEach(([x, z], i) => (i ? ctx.lineTo(toX(x), toY(z)) : ctx.moveTo(toX(x), toY(z))));
        ctx.closePath();
        const hot = r.id === hovered || r.id === currentRoom;
        ctx.fillStyle = hot ? "rgba(56,232,255,0.14)" : "rgba(255,255,255,0.035)";
        ctx.fill();
        if (hot) {
          ctx.strokeStyle = "rgba(56,232,255,0.55)";
          ctx.lineWidth = 1;
          ctx.stroke();
        }
      }
      if (plan) {
        ctx.strokeStyle = "rgba(220,232,245,0.62)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        for (let i = 0; i < plan.length; i += 4) {
          ctx.moveTo(toX(plan[i]), toY(plan[i + 1]));
          ctx.lineTo(toX(plan[i + 2]), toY(plan[i + 3]));
        }
        ctx.stroke();
      }
      // devices on this floor
      const live = useLive.getState();
      if (live.link === "live" && live.timeline.t === null) {
        for (const dv of Object.values(live.devices)) {
          const p = dv.position;
          if (!p || (p.floor ?? activeFloor) !== activeFloor || !visible(dv, live.filters)) continue;
          ctx.globalAlpha = dv.online ? 0.95 : 0.3;
          ctx.fillStyle = dv.kind === "ble" ? COLORS.ble : COLORS.wifi;
          ctx.beginPath();
          ctx.arc(toX(p.x), toY(p.z), dv.id === live.selected ? 3.2 : 2, 0, Math.PI * 2);
          ctx.fill();
          if (dv.id === live.selected) {
            ctx.strokeStyle = ctx.fillStyle;
            ctx.beginPath();
            ctx.arc(toX(p.x), toY(p.z), 6, 0, Math.PI * 2);
            ctx.stroke();
          }
        }
        ctx.globalAlpha = 1;
      }
      // viewer: dot + view cone
      const px = toX(telemetry.x);
      const py = toY(telemetry.z);
      const a = ((telemetry.heading + (manifest!.northDeg ?? 0)) * Math.PI) / 180;
      const fx = Math.sin(a);
      const fy = -Math.cos(a);
      const cone = navMode === "walk" ? 30 : 22;
      const spread = 0.55;
      const grad = ctx.createRadialGradient(px, py, 0, px, py, cone);
      grad.addColorStop(0, "rgba(56,232,255,0.45)");
      grad.addColorStop(1, "rgba(56,232,255,0)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.moveTo(px, py);
      ctx.arc(px, py, cone, Math.atan2(fy, fx) - spread, Math.atan2(fy, fx) + spread);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = "#38E8FF";
      ctx.shadowColor = "#38E8FF";
      ctx.shadowBlur = 8;
      ctx.beginPath();
      ctx.arc(px, py, 3, 0, Math.PI * 2);
      ctx.fill();
      ctx.shadowBlur = 0;
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [manifest, activeFloor, plans, navMode, hovered, currentRoom]);

  const onClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const s = useStore.getState();
    const b = s.manifest?.bounds;
    if (!b) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const w = b.max[0] - b.min[0];
    const d = b.max[2] - b.min[2];
    const scale = (SIZE - PAD * 2) / Math.max(w, d);
    const x = (e.clientX - rect.left - (SIZE - w * scale) / 2) / scale + b.min[0];
    const z = (e.clientY - rect.top - (SIZE - d * scale) / 2) / scale + b.min[2];
    if (s.navMode === "walk") {
      s.requestTeleport(s.activeFloor, x, z);
    } else {
      const room = s.manifest!.rooms.find((r) => r.floor === s.activeFloor && pointInPolygon(x, z, r.polygon));
      if (room) s.requestFocus(room);
    }
  };

  return (
    <div className="minimap glass">
      <canvas ref={canvas} style={{ width: SIZE, height: SIZE }} onClick={onClick}
              title={navMode === "walk" ? "Click to walk there" : "Click a room to fly there"} />
    </div>
  );
}
