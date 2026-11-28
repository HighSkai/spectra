import type { SceneManifest } from "../types";

export function sceneFromUrl(): string {
  const p = new URLSearchParams(window.location.search).get("scene");
  return p && /^[A-Za-z0-9_-]{1,64}$/.test(p) ? p : "demo";
}

export function sceneBaseUrl(name: string): string {
  return `/scenes/${encodeURIComponent(name)}/`;
}

export async function loadManifest(name: string): Promise<SceneManifest> {
  const res = await fetch(`${sceneBaseUrl(name)}scene.json`, { cache: "no-cache" });
  if (!res.ok) {
    throw new Error(
      res.status === 404
        ? `Scene "${name}" not found. Build it with: spectra-capture web --scene ${name}`
        : `Could not load scene "${name}" (HTTP ${res.status})`,
    );
  }
  const m = (await res.json()) as SceneManifest;
  if (m.spectra !== 1) throw new Error(`Unsupported scene.json version ${m.spectra}`);
  m.rooms ??= [];
  m.floors ??= [];
  return m;
}

export async function saveRooms(name: string, m: SceneManifest): Promise<void> {
  const res = await fetch(`/api/scenes/${encodeURIComponent(name)}/rooms`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ rooms: m.rooms, floors: m.floors.map((f) => ({ id: f.id, name: f.name })) }),
  });
  if (!res.ok) {
    const msg = await res.json().catch(() => ({ error: res.statusText }));
    throw new Error(msg.error ?? `HTTP ${res.status}`);
  }
}

/** Fallback when the server can't save (static hosting): download the edited scene.json. */
export function downloadManifest(m: SceneManifest) {
  const blob = new Blob([JSON.stringify(m, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "scene.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
