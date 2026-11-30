/** Left tool strip, Photoshop style: one column of tools with their shortcut in the tooltip. */
import type { ReactElement } from "react";
import { cmd, TOOLS } from "../commands";
import { useMeasure } from "../state/measure";
import { useView } from "../state/view";
import type { Tool } from "../types";
import { Icon } from "./Icons";

const ICONS: Record<Tool, (p: { size?: number }) => ReactElement> = {
  navigate: Icon.navigate,
  distance: Icon.distance,
  path: Icon.path,
  area: Icon.area,
  angle: Icon.angle,
  height: Icon.height,
  planes: Icon.planes,
  point: Icon.point,
};

export function Toolbar() {
  const tool = useMeasure((s) => s.tool);
  const nav = useView((s) => s.nav);
  const section = useView((s) => s.section.enabled);
  const groups: Tool[][] = [["navigate"], ["distance", "path", "area", "angle"], ["height", "planes", "point"]];
  return (
    <div className="toolbar" role="toolbar" aria-label="Tools">
      {groups.map((g, i) => (
        <div key={i} className="tool-group">
          {g.map((id) => {
            const t = TOOLS.find((x) => x.id === id)!;
            const I = ICONS[id];
            return (
              <button key={id} className={`tool${tool === id ? " active" : ""}`} title={`${t.label} (${t.key})`}
                      aria-pressed={tool === id} onClick={() => cmd.setTool(id)}>
                <I />
              </button>
            );
          })}
        </div>
      ))}
      <div className="tool-group">
        <button className={`tool${nav === "walk" ? " active" : ""}`} title="Walk mode (W)" aria-pressed={nav === "walk"} onClick={cmd.toggleWalk}>
          <Icon.walk />
        </button>
        <button className={`tool${section ? " active" : ""}`} title="Section box (S)" aria-pressed={section} onClick={cmd.toggleSection}>
          <Icon.section />
        </button>
        <button className="tool" title="Frame all (F)" onClick={() => cmd.view("frame")}>
          <Icon.frame />
        </button>
      </div>
      <div className="tool-spacer" />
      <div className="tool-group">
        <button className="tool" title="Calibrate scale (Ctrl+K)" onClick={cmd.calibrate}>
          <Icon.calibrate />
        </button>
      </div>
    </div>
  );
}
