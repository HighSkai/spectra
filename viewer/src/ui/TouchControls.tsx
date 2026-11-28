/** Phone walk controls: virtual joystick on the left, drag anywhere else to look. */
import { useEffect, useRef, useState } from "react";
import { touchInput } from "../lib/live";

const RADIUS = 52;

export function TouchControls() {
  const base = useRef<HTMLDivElement>(null);
  const [knob, setKnob] = useState<{ x: number; y: number } | null>(null);
  const active = useRef<number | null>(null);

  useEffect(
    () => () => {
      touchInput.moveX = touchInput.moveY = 0;
    },
    [],
  );

  const update = (e: React.PointerEvent) => {
    const r = base.current!.getBoundingClientRect();
    let dx = e.clientX - (r.left + r.width / 2);
    let dy = e.clientY - (r.top + r.height / 2);
    const len = Math.hypot(dx, dy);
    if (len > RADIUS) {
      dx = (dx / len) * RADIUS;
      dy = (dy / len) * RADIUS;
    }
    setKnob({ x: dx, y: dy });
    touchInput.moveX = dx / RADIUS;
    touchInput.moveY = -dy / RADIUS;
  };

  return (
    <div className="touch-joystick" ref={base}
         onPointerDown={(e) => {
           e.stopPropagation();
           active.current = e.pointerId;
           (e.target as HTMLElement).setPointerCapture(e.pointerId);
           update(e);
         }}
         onPointerMove={(e) => active.current === e.pointerId && update(e)}
         onPointerUp={(e) => {
           if (active.current !== e.pointerId) return;
           active.current = null;
           setKnob(null);
           touchInput.moveX = touchInput.moveY = 0;
         }}
         onPointerCancel={() => {
           active.current = null;
           setKnob(null);
           touchInput.moveX = touchInput.moveY = 0;
         }}>
      <div className="knob" style={knob ? { transform: `translate(${knob.x}px, ${knob.y}px)` } : undefined} />
    </div>
  );
}
