/**
 * Dev/preview-server routes for scene data (Phase 3's FastAPI backend will serve the same URLs):
 *
 *   GET /api/scenes                  -> [{ name, title }] for every scenes/<name>/web/scene.json
 *   GET /scenes/<name>/<file>        -> scenes/<name>/web/<file>  (only the web/ folder is exposed)
 *   PUT /api/scenes/<name>/rooms     -> { rooms, floors? } written into that scene.json
 */
import fs from "node:fs";
import path from "node:path";
import type { IncomingMessage, ServerResponse } from "node:http";
import type { Plugin } from "vite";

const TYPES: Record<string, string> = {
  ".json": "application/json; charset=utf-8",
  ".glb": "model/gltf-binary",
  ".gltf": "model/gltf+json",
  ".spz": "application/octet-stream",
  ".ply": "application/octet-stream",
  ".sog": "application/octet-stream",
  ".rad": "application/octet-stream",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".webp": "image/webp",
};

const NAME = /^[A-Za-z0-9_-]{1,64}$/;

/** Absolute path of a file inside scenes/<name>/web, or null if the request tries to escape it. */
export function resolveSceneFile(scenesDir: string, name: string, file: string): string | null {
  if (!NAME.test(name)) return null;
  const webDir = path.resolve(scenesDir, name, "web");
  let decoded: string;
  try {
    decoded = decodeURIComponent(file);
  } catch {
    return null;
  }
  const target = path.resolve(webDir, decoded);
  if (target !== webDir && !target.startsWith(webDir + path.sep)) return null;
  return target;
}

function send(res: ServerResponse, status: number, body: unknown) {
  res.statusCode = status;
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.end(JSON.stringify(body));
}

function readBody(req: IncomingMessage, limit = 1_000_000): Promise<string> {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks: Buffer[] = [];
    req.on("data", (c: Buffer) => {
      size += c.length;
      if (size > limit) {
        reject(new Error("body too large"));
        req.destroy();
      } else chunks.push(c);
    });
    req.on("end", () => resolve(Buffer.concat(chunks).toString("utf8")));
    req.on("error", reject);
  });
}

type Polygon = [number, number][];
interface RoomIn {
  id: string;
  name: string;
  floor: number;
  polygon: Polygon;
}

export function validateRooms(rooms: unknown): RoomIn[] {
  if (!Array.isArray(rooms)) throw new Error("rooms must be an array");
  return rooms.map((r, i) => {
    const room = r as Partial<RoomIn>;
    if (typeof room.id !== "string" || !room.id) throw new Error(`room ${i}: id missing`);
    if (typeof room.name !== "string" || room.name.length > 80) throw new Error(`room ${i}: bad name`);
    if (typeof room.floor !== "number") throw new Error(`room ${i}: floor missing`);
    if (!Array.isArray(room.polygon) || room.polygon.length < 3) throw new Error(`room ${i}: polygon needs 3+ points`);
    const polygon = room.polygon.map((p) => {
      if (!Array.isArray(p) || p.length !== 2 || !p.every((v) => Number.isFinite(v))) {
        throw new Error(`room ${i}: polygon points must be [x, z]`);
      }
      return [Number(p[0]), Number(p[1])] as [number, number];
    });
    return { id: room.id, name: room.name.trim() || "Room", floor: room.floor, polygon };
  });
}

export function scenesPlugin(scenesDir: string): Plugin {
  const handler = async (req: IncomingMessage, res: ServerResponse, next: () => void) => {
    const url = new URL(req.url ?? "/", "http://localhost");
    const parts = url.pathname.split("/").filter(Boolean);
    try {
      if (parts[0] === "api" && parts[1] === "scenes") {
        if (parts.length === 2 && req.method === "GET") {
          const names = fs.existsSync(scenesDir) ? fs.readdirSync(scenesDir) : [];
          const list = names
            .filter((n) => NAME.test(n) && fs.existsSync(path.join(scenesDir, n, "web", "scene.json")))
            .map((n) => {
              const m = JSON.parse(fs.readFileSync(path.join(scenesDir, n, "web", "scene.json"), "utf8"));
              return { name: n, title: m.name ?? n };
            });
          return send(res, 200, list);
        }
        if (parts.length === 4 && parts[3] === "rooms" && req.method === "PUT") {
          const file = resolveSceneFile(scenesDir, parts[2], "scene.json");
          if (!file || !fs.existsSync(file)) return send(res, 404, { error: "scene not found" });
          const body = JSON.parse(await readBody(req));
          const manifest = JSON.parse(fs.readFileSync(file, "utf8"));
          manifest.rooms = validateRooms(body.rooms);
          if (Array.isArray(body.floors)) {
            for (const f of body.floors) {
              const target = manifest.floors?.find((x: { id: number }) => x.id === f.id);
              if (target && typeof f.name === "string") target.name = f.name.slice(0, 60);
            }
          }
          fs.writeFileSync(file + ".tmp", JSON.stringify(manifest, null, 2));
          fs.renameSync(file + ".tmp", file);
          return send(res, 200, { ok: true, rooms: manifest.rooms.length });
        }
        return send(res, 405, { error: "method not allowed" });
      }
      if (parts[0] === "scenes" && parts.length >= 3 && (req.method === "GET" || req.method === "HEAD")) {
        const file = resolveSceneFile(scenesDir, parts[1], parts.slice(2).join("/"));
        if (!file) return send(res, 403, { error: "forbidden" });
        if (!fs.existsSync(file) || !fs.statSync(file).isFile()) return send(res, 404, { error: "not found" });
        const stat = fs.statSync(file);
        res.statusCode = 200;
        res.setHeader("Content-Type", TYPES[path.extname(file).toLowerCase()] ?? "application/octet-stream");
        res.setHeader("Content-Length", String(stat.size));
        res.setHeader("Cache-Control", path.basename(file) === "scene.json" ? "no-cache" : "max-age=300");
        if (req.method === "HEAD") return res.end();
        fs.createReadStream(file).pipe(res);
        return;
      }
    } catch (err) {
      return send(res, 400, { error: (err as Error).message });
    }
    next();
  };
  return {
    name: "spectra-scenes",
    configureServer(server) {
      server.middlewares.use(handler);
    },
    configurePreviewServer(server) {
      server.middlewares.use(handler);
    },
  };
}
