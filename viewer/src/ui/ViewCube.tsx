/** Navigation cube in the corner of the viewport: shows the orientation, click a face to look from there. */
import { useEffect, useRef } from "react";
import { cmd } from "../commands";
import { liveCamera } from "../lib/live";
import type { ViewName } from "../state/view";

const FACES: { id: string; label: string; view: ViewName; transform: string }[] = [
  { id: "front", label: "FRONT", view: "front", transform: "translateZ(33px)" },
  { id: "back", label: "BACK", view: "back", transform: "rotateY(180deg) translateZ(33px)" },
  { id: "right", label: "RIGHT", view: "right", transform: "rotateY(90deg) translateZ(33px)" },
  { id: "left", label: "LEFT", view: "left", transform: "rotateY(-90deg) translateZ(33px)" },
  { id: "top", label: "TOP", view: "top", transform: "rotateX(90deg) translateZ(33px)" },
  { id: "bottom", label: "BOTTOM", view: "top", transform: "rotateX(-90deg) translateZ(33px)" },
];

export function ViewCube() {
  const cube = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      const e = liveCamera.view.elements;
      // The view rotation conjugated by a Y flip (three.js is y-up, CSS y-down): F·R·F, column-major.
      const m = [e[0], -e[1], e[2], 0, -e[4], e[5], -e[6], 0, e[8], -e[9], e[10], 0, 0, 0, 0, 1];
      if (cube.current) cube.current.style.transform = `translateZ(-120px) matrix3d(${m.join(",")})`;
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);
  return (
    <div className="viewcube" aria-label="View cube">
      <div className="vc-stage">
        <div className="vc-cube" ref={cube}>
          {FACES.map((f) => (
            <button key={f.id} className={`vc-face ${f.id}`} style={{ transform: f.transform }} onClick={() => cmd.view(f.view)}
                    title={`${f.label[0]}${f.label.slice(1).toLowerCase()} view`}>
              {f.label}
            </button>
          ))}
        </div>
      </div>
      <button className="vc-home" title="Three-quarter view (Num 0)" onClick={() => cmd.view("iso")}>⌂</button>
    </div>
  );
}
