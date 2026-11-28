/** 24 h scrubber: drag to rewind the house, press play to replay it, LIVE to come back. */
import { useEffect, useMemo, useRef } from "react";
import { useLive } from "../live/store";

const REPLAY_SPEED = 120; // seconds of history per second

function clock(t: number) {
  const d = new Date(t * 1000);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

export function Timeline() {
  const tl = useLive((s) => s.timeline);
  const scrub = useLive((s) => s.scrub);
  const setPlaying = useLive((s) => s.setPlaying);
  const openTimeline = useLive((s) => s.openTimeline);
  const track = useRef<HTMLDivElement>(null);
  const data = tl.data;
  const now = data?.now ?? Date.now() / 1000;
  const since = data?.since ?? now - 86400;
  const frac = (t: number) => (t - since) / (now - since);

  useEffect(() => {
    if (!tl.playing) return;
    let last = performance.now();
    let raf = 0;
    const step = (ms: number) => {
      const s = useLive.getState().timeline;
      const t = (s.t ?? since) + ((ms - last) / 1000) * REPLAY_SPEED;
      last = ms;
      if (t >= now) {
        scrub(null);
        return;
      }
      scrub(t);
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [tl.playing, since, now, scrub]);

  const hours = useMemo(() => {
    const out: number[] = [];
    for (let t = Math.ceil(since / 3600) * 3600; t < now; t += 3600) out.push(t);
    return out;
  }, [since, now]);
  const marks = useMemo(() => (data?.events ?? []).filter((e) => ["new", "online", "offline", "blocked"].includes(e.type)
    && !(e.detail as { learning?: boolean }).learning), [data]);

  if (!tl.open) return null;
  const at = (clientX: number) => {
    const r = track.current!.getBoundingClientRect();
    const k = Math.min(Math.max((clientX - r.left) / r.width, 0), 1);
    return k > 0.995 ? null : since + k * (now - since);
  };
  const onDown = (e: React.PointerEvent) => {
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    setPlaying(false);
    scrub(at(e.clientX));
  };
  const onMove = (e: React.PointerEvent) => {
    if (e.buttons & 1) scrub(at(e.clientX));
  };
  const head = tl.t === null ? 1 : frac(tl.t);

  return (
    <div className="timeline glass">
      <button className="tl-play" onClick={() => setPlaying(!tl.playing)} aria-label={tl.playing ? "Pause" : "Replay"}>
        {tl.playing ? <svg viewBox="0 0 12 12"><path d="M3 2h2v8H3zM7 2h2v8H7z" /></svg>
          : <svg viewBox="0 0 12 12"><path d="M3 2l7 4-7 4z" /></svg>}
      </button>
      <div className="tl-track" ref={track} onPointerDown={onDown} onPointerMove={onMove}>
        {hours.map((h) => (
          <i key={h} className={`tl-hour${new Date(h * 1000).getHours() % 6 === 0 ? " major" : ""}`}
             style={{ left: `${frac(h) * 100}%` }}>
            {new Date(h * 1000).getHours() % 6 === 0 && <span className="mono">{clock(h)}</span>}
          </i>
        ))}
        {marks.map((e) => (
          <b key={e.id} className={`tl-mark ${e.type} ${e.detail.kind ?? ""}`} style={{ left: `${frac(e.ts) * 100}%` }}
             title={`${clock(e.ts)} ${e.type}: ${e.detail.name ?? ""}`} />
        ))}
        <div className="tl-fill" style={{ transform: `scaleX(${head})` }} />
        <div className="tl-head" style={{ left: `${head * 100}%` }} />
      </div>
      <div className="tl-time mono">{tl.loading ? "loading" : tl.t === null ? "now" : clock(tl.t)}</div>
      <button className={`tl-live mono${tl.t === null ? " on" : ""}`} onClick={() => scrub(null)}>LIVE</button>
      <button className="close" onClick={() => openTimeline(false)} aria-label="Close timeline">×</button>
    </div>
  );
}
