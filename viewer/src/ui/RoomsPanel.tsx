import { useEffect } from "react";
import { downloadManifest, saveRooms } from "../scene/manifest";
import { floorById, useStore } from "../state/store";

export function RoomsPanel() {
  const open = useStore((s) => s.panel === "rooms");
  const manifest = useStore((s) => s.manifest);
  const sceneName = useStore((s) => s.sceneName);
  const activeFloor = useStore((s) => s.activeFloor);
  const editor = useStore((s) => s.editor);
  const navMode = useStore((s) => s.navMode);
  const s = useStore.getState();
  const floor = floorById(manifest, activeFloor);
  const rooms = manifest?.rooms.filter((r) => r.floor === activeFloor) ?? [];

  useEffect(() => {
    if (!editor.drawing) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === "INPUT") return;
      if (e.key === "Escape") useStore.getState().cancelDrawing();
      if (e.key === "Backspace") useStore.getState().undoPoint();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [editor.drawing]);

  const save = async () => {
    const m = useStore.getState().manifest;
    if (!m) return;
    s.setEditor({ saving: true, message: null });
    try {
      await saveRooms(sceneName, m);
      s.setEditor({ saving: false, dirty: false, message: "Saved to scene.json" });
    } catch (err) {
      s.setEditor({ saving: false, message: `Couldn't save (${(err as Error).message}) - downloaded instead` });
      downloadManifest(m);
    }
  };

  const draw = () => {
    if (navMode !== "orbit") s.setNavMode("orbit");
    s.startDrawing();
  };

  return (
    <aside className={`panel glass right${open ? " open" : ""}`} aria-hidden={!open}>
      <header>
        <h2>Rooms</h2>
        <button className="close" onClick={() => s.setPanel(null)} aria-label="Close">×</button>
      </header>
      {floor && (
        <section>
          <label className="field-label" htmlFor="floor-name">Floor name</label>
          <input id="floor-name" className="text" value={floor.name} maxLength={60}
                 onChange={(e) => s.renameFloor(floor.id, e.target.value)} />
        </section>
      )}
      <section className="room-list">
        {rooms.length === 0 && <p className="dim">No rooms on this floor yet.</p>}
        {rooms.map((r) => (
          <div key={r.id} className={`room-row${editor.drawing ? " disabled" : ""}`}
               onMouseEnter={() => s.setHoveredRoom(r.id)} onMouseLeave={() => s.setHoveredRoom(null)}>
            <input className="text" value={r.name} maxLength={80} aria-label="Room name"
                   onChange={(e) => s.upsertRoom({ ...r, name: e.target.value })} />
            <button className="ghost" title="Fly to room" onClick={() => s.requestFocus(r)}>◎</button>
            <button className="ghost danger" title="Delete room" onClick={() => s.deleteRoom(r.id)}>×</button>
          </div>
        ))}
      </section>
      <section className="actions">
        {editor.drawing ? (
          <>
            <p className="dim">Click corners on the floor. Click the first corner again to close the room.
              {editor.points.length > 0 && <span className="mono"> {editor.points.length} pts</span>}</p>
            <div className="row">
              <button className="ghost" onClick={() => s.undoPoint()} disabled={!editor.points.length}>Undo</button>
              <button className="ghost" onClick={() => s.cancelDrawing()}>Cancel</button>
            </div>
          </>
        ) : (
          <button className="primary" onClick={draw}>+ Draw room</button>
        )}
        <button className="primary" onClick={save} disabled={!editor.dirty || editor.saving}>
          {editor.saving ? "Saving…" : editor.dirty ? "Save changes" : "Saved"}
        </button>
        {editor.message && <p className="message mono">{editor.message}</p>}
      </section>
    </aside>
  );
}
