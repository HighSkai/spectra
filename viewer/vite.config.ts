/// <reference types="vitest/config" />
import { fileURLToPath } from "node:url";
import path from "node:path";
import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import { scenesPlugin } from "./server/scenes.ts";

const here = path.dirname(fileURLToPath(import.meta.url));
const scenesDir = process.env.SPECTRA_SCENES ?? path.resolve(here, "../scenes");

export default defineConfig(({ mode }) => {
  // `npm run dev:live` (or SPECTRA_BACKEND=http://host:8420) sends /api, with the live WebSocket, and /scenes to
  // the Phase 3 backend. Without it the dev server serves scenes itself and the viewer runs without devices.
  const env = loadEnv(mode, here, "SPECTRA_");
  const backend = process.env.SPECTRA_BACKEND ?? env.SPECTRA_BACKEND ?? (mode === "live" ? "http://localhost:8420" : undefined);
  const proxy = backend ? { "/api": { target: backend, ws: true }, "/scenes": { target: backend } } : undefined;
  return {
    plugins: [react(), ...(backend ? [] : [scenesPlugin(scenesDir)])],
    server: { host: true, port: 5173, proxy },
    preview: { host: true, port: 4173 },
    build: { target: "es2022", chunkSizeWarningLimit: 4000 },
    worker: { format: "es" },
    test: { environment: "node", include: ["tests/**/*.test.ts"] },
  };
});
