/** Shown when the backend wants a pairing key: the house scan and device list stay private on a shared Wi-Fi. */
import { useState } from "react";
import { api } from "../live/api";

export function PairScreen({ onPaired }: { onPaired: () => void }) {
  const [key, setKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.pair(key.trim());
      onPaired();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="loading">
      <form className="loading-inner pair glass" onSubmit={submit}>
        <div className="brand big"><span className="brand-mark" />SPECTRA</div>
        <p>Pair this browser with your Spectra server.</p>
        <p className="mono dim small">The key is printed when the server starts (or run <b>spectra-server key</b>).
          Opening the printed link pairs automatically.</p>
        <input className="text mono" autoFocus value={key} onChange={(e) => setKey(e.target.value)}
               placeholder="pairing key" autoComplete="off" spellCheck={false} />
        <button className="primary" disabled={busy || key.trim().length < 8}>{busy ? "Pairing…" : "Pair"}</button>
        {error && <p className="message error">{error}</p>}
      </form>
    </div>
  );
}

/** A key passed as #key=... in the pairing link, removed from the address bar once read. */
export function keyFromHash(): string | null {
  const m = /(?:^#|&)key=([^&]+)/.exec(location.hash);
  if (!m) return null;
  history.replaceState(null, "", location.pathname + location.search);
  return decodeURIComponent(m[1]);
}
