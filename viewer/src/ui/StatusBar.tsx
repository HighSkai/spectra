/** Bottom status bar: cursor position and snap, scale/calibration state, units, frame rate. */
import { formatLength } from "../lib/units";
import { useApp } from "../state/app";
import { useMeasure } from "../state/measure";
import { useView } from "../state/view";

const SNAP: Record<string, string> = {
  corner: "Corner", edge: "Edge", vertex: "Vertex", plane: "Fitted surface", surface: "Surface", axis: "Axis lock",
};

export function StatusBar() {
  const hover = useView((s) => s.hover);
  const fps = useView((s) => s.fps);
  const load = useView((s) => s.load);
  const manifest = useView((s) => s.manifest);
  const nav = useView((s) => s.nav);
  const locked = useView((s) => s.pointerLocked);
  const units = useApp((s) => s.prefs.units);
  const decimals = useApp((s) => s.prefs.decimals);
  const cal = useMeasure((s) => s.doc.calibration);
  const draft = useMeasure((s) => s.draft);
  const count = useMeasure((s) => s.doc.items.length);
  const f = (v: number) => formatLength(v, units, decimals);
  const tier = manifest?.assets.splats?.find((t) => t.id === "high") ?? manifest?.assets.splats?.[0];

  let left = "Ready";
  if (nav === "walk") left = locked ? "Walking: WASD to move, Shift to run, Esc to release the mouse" : "Walk mode: click the view to look around";
  else if (draft) left = `${draft.points.length} point${draft.points.length === 1 ? "" : "s"} placed · Enter to finish · Backspace to undo a point · Esc to cancel`;
  else if (load.measure === "loading" || (manifest && load.mesh < 1)) left = "Loading the LiDAR mesh…";
  else if (load.splatState === "loading") left = `Loading the splat… ${Math.round(load.splat * 100)}%`;

  return (
    <div className="statusbar">
      <span className="sb-left">{left}</span>
      <span className="sb-fill" />
      {hover && (
        <span className="sb-cell mono" title="Cursor position (world frame: Y is up, 0 is the ground floor)">
          X {f(hover.p[0])} &nbsp; Y {f(hover.p[1])} &nbsp; Z {f(hover.p[2])} &nbsp;·&nbsp; {hover.axis ? `${hover.axis.toUpperCase()} axis` : SNAP[hover.snap]}
        </span>
      )}
      <span className={`sb-cell${cal ? " ok" : ""}`} title={cal ? `Calibrated against "${cal.referenceName}"` : "Lengths use the LiDAR scan's own scale. Calibrate against a known length for best accuracy."}>
        {cal ? `Scale ×${cal.scale.toFixed(4)} (calibrated)` : "Scale: LiDAR"}
      </span>
      <span className="sb-cell">{count} measurement{count === 1 ? "" : "s"}</span>
      {tier && <span className="sb-cell">{(tier.count / 1e6).toFixed(2)}M splats</span>}
      <span className="sb-cell mono">{fps} fps</span>
    </div>
  );
}
