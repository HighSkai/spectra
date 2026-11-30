/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run dev` expects the Spectra app server running with `spectra --dev` (no session token);
// /api and /p (project files) are forwarded to it. The built viewer (npm run build) is served by
// the app itself.
const app = process.env.SPECTRA_APP ?? "http://127.0.0.1:47821";

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, proxy: { "/api": { target: app }, "/p": { target: app } } },
  build: { target: "es2022", chunkSizeWarningLimit: 8000 },
  worker: { format: "es" },
  test: { environment: "node", include: ["tests/**/*.test.ts"] },
});
