# Spectra viewer (Phases 2 and 3)

This is the browser viewer for the home digital twin, built with React + react-three-fiber + [Spark](https://sparkjs.dev). It loads a scene produced by the Phase 1 capture pipeline (`scenes/<name>/web/`). You can walk through the house in first person or orbit it as a dollhouse, and switch between the blueprint mesh and the photoreal Gaussian splat with a scan-line sweep.

## Run it

Requirements: Node 20+, and a scene built by `spectra-capture web`. The `demo` scene is enough to start.

```powershell
cd viewer
npm install
npm run dev
```

- Open <http://localhost:5173/?scene=demo>. `?scene=<name>` picks `scenes/<name>/web/scene.json`.
- From your phone on the same Wi-Fi, open `http://<laptop-ip>:5173/?scene=demo`. The dev server listens on the LAN.
- For a production build, run `npm run build` and then `npm run preview`, which serves the same `/scenes` routes on port 4173. In the real setup, the Phase 3 backend serves `dist/` and the scenes itself (`http://elitebook:8420`).

**With live devices (Phase 3).** Start the backend (`backend/README.md`; `spectra-server --sim` gives a simulated home on the demo scene), then:

```powershell
npm run dev:live        # proxies /api (and the live WebSocket) and /scenes to http://localhost:8420
```

`SPECTRA_BACKEND=http://host:8420` points it at another backend. The first visit asks for the pairing key from the server log (or open the printed `#key=` link).

To regenerate the demo house with its room outlines:

```powershell
cd ..\capture
.\.venv\Scripts\spectra-capture demo --scene demo
.\.venv\Scripts\spectra-capture mesh --scene demo --input raw/lidar_demo.ply
.\.venv\Scripts\spectra-capture align --scene demo --auto
.\.venv\Scripts\spectra-capture web --scene demo
.\.venv\Scripts\python scripts\demo_rooms.py        # demo only; real scenes use the room editor
```

## Controls

| | Desktop | Phone |
|---|---|---|
| Mesh ↔ realistic | `R` or the bottom switch | bottom switch |
| Orbit ↔ walk | `O` or the bottom switch | bottom switch |
| Walk | click to capture the mouse, then `WASD`/arrows; hold `Shift` to run; `Esc` releases the mouse | left joystick to move, drag anywhere to look |
| Orbit | drag to rotate, right-drag to pan, scroll to zoom (toward the cursor) | one finger rotates, two fingers pan and zoom |
| Floors | `1`–`9`, or the floor buttons on the right | floor buttons |
| Rooms | click a label to fly there; click the minimap (in walk mode: walk there) | tap |
| Devices | `D`, or the device count; click a marker or a row to open it | tap |
| Pin a device | drag its marker across the floor (orbit mode), or **Pin on map** in its panel, then click the floor | **Pin on map**, then tap |
| Timeline | `T` or the clock button: drag to rewind 24 h, ▶ replays at 2 min/s, **LIVE** returns | same |
| Cancel placing | `Esc` | the panel button |

## What's in it

| Spec item | Implementation |
|---|---|
| Walk mode with collision, eye-height lock, smooth acceleration | `src/lib/collision.ts`. A capsule (radius 0.25 m) collides against the BVH of `collision.glb` and starts 0.4 m above the feet, so steps never block it sideways. A ground probe glides the feet onto stairs (eye stays 1.6 m above the floor), gravity applies off ledges, velocity eases toward the input, and movement is sub-stepped so you can't tunnel through thin scanned walls |
| Orbit + dollhouse cutaway | drei `CameraControls` (camera-controls). The ceiling and every floor above the active one are clipped at `ceiling − 6 cm`, for both the mesh shaders and the splat |
| Mesh mode: glowing edges fading with distance, faint fill, moving floor grid | `src/three/materials.ts`. The dark fill occludes like a solid model. Feature edges (> 28°) are drawn additively and fade with distance from the eye in walk mode, and past the far side of the house in orbit mode. Each floor gets a blueprint grid with a slow wave of light rolling outward |
| Scan-line transition | `src/three/TransitionDriver.tsx` moves one world-space height over 1.8 s (ease-in-out). The mesh shaders discard below it. A Spark `worldModifier` (`src/three/Splats.tsx`) hides splats above it and tints the ones at the line cyan. The line rises floor → ceiling going to realistic and sinks going back |
| Room labels, minimap, floor selector | Labels are HTML tags projected from each room's centre every frame (`src/ui/RoomLabels.tsx`). Hovering one makes the room outline glow through the bloom pass. The minimap is the collision mesh sliced at wall height, plus rooms, your position and view cone. The floor selector glides the camera, or teleports you in walk mode |
| 60 fps laptop / 30 fps phone, quality slider | Low / Medium / High / Ultra (`src/lib/quality.ts`) control pixel ratio, splat tier (`splat_low`/`splat_high`), bloom, SMAA and Spark's `maxStdDev`. Phones start at Low. Quality steps down automatically when drei's `PerformanceMonitor` sees the frame rate drop |
| HUD: corner brackets, compass, room name, device count | `src/ui/Hud.tsx`. The compass tape and minimap update every frame without React re-renders (`src/lib/live.ts`). The device count shows 0 / "no backend" until Phase 3 |
| Panels: frosted glass, slide in from the edge | `src/styles/app.css` (`.panel`): 14 px backdrop blur, 1 px border, 520 ms ease-out slide |
| Room editor | Rooms panel → **Draw room** → click corners on the floor (snapped to 5 cm), then click the first corner to close. Rename and delete rooms and floors in the panel. **Save** writes them into `scene.json` through the dev server, or downloads the file if the server can't save |

### Phase 3: devices (`src/live/`, `src/three/DeviceMarkers.tsx`, `src/ui/`)

| Spec item | Implementation |
| --- | --- |
| Markers: orbs with RSSI rings, pulse speed from traffic, dimming when idle | `markerMaterials.ts`. A camera-facing quad draws an HDR core (so it blooms), ripples that reach further with stronger RSSI and travel faster with more activity (DNS queries per minute from Sinkhole, or multicast chatter), and a footprint ring on the floor as wide as the position's uncertainty. Wi-Fi is cyan, Bluetooth violet. Idle devices drop to 55%, offline ones turn grey at 22%. A faint second pass shows markers through walls. In realistic mode a depth-only copy of the house keeps walls in front of markers behind them |
| Drag-to-pin | Press a marker and drag it (orbit mode). It moves at its own height and saves on release (`PUT /api/devices/<id>/pin`). For Bluetooth devices a pin also means "this sits still", which calibrates the nodes |
| Details panel: signal history, Sinkhole block | `DevicesPanel.tsx` + `SignalChart.tsx` (hand-drawn SVG). Bluetooth: RSSI per ESPresense node over 1/6/24 h. Wi-Fi: activity per minute with online/offline marks. Also: name editing, Mine/Guest/Unknown, vendor, IP, MAC, sources, services, NetPulse status, fingerprint explanation, pin/unpin, **Follows** (link a Wi-Fi device to its Bluetooth twin), hide, forget, and **Block in Sinkhole** with a two-step confirm |
| BLE MAC randomization: group by fingerprint, label unknowns | Devices whose identity is only an advertisement fingerprint carry an "unverified" tag and an explanation. Faint ones (heard by one node, far away) are hidden by default, and so is anything placed outside the walls; the panel filters show them |
| Animated new-device alert | `Alerts.tsx`: a frosted card drops in under the compass with a scan sweep, and the marker sends out a one-off shockwave. Click it to open the device |
| 24 h timeline scrubber | `Timeline.tsx` + `positionAt()` in `src/live/logic.ts`: every device's stored track, interpolated on a floor and snapped across floors. Event ticks mark new devices; gaps hide a device that was away |
| HUD device count | Live count of online devices (Wi-Fi / BLE split) and the link state. Click it for the list |
| Pairing | `PairScreen.tsx`. A `#key=` link pairs automatically and the key leaves the address bar |

With devices on the map, room labels stop catching clicks so they don't sit on top of a marker you want to drag; rooms are still a click away on the minimap and in the Rooms panel. The minimap shows device dots too.

### Design tokens (`src/styles/tokens.css`)

- Colours: background `#0A0D12`; cyan `#38E8FF` for UI and Wi-Fi; violet `#A98BFF` for Bluetooth only. Everything else is white at low opacity. The one exception is a muted red for "blocked" and errors.
- Fonts: Space Grotesk for headings and labels, JetBrains Mono for data. Both are self-hosted via @fontsource, so the viewer works on a LAN with no internet.
- Motion: every animation eases, and the camera always glides; it never snaps.

## Scene data API

The dev server and `vite preview` implement these routes in `server/scenes.ts`; the Phase 3 backend implements the same URLs (`backend/src/spectra_server/api.py`), plus the device API.

| Route | |
|---|---|
| `GET /api/scenes` | `[{ name, title }]` for every `scenes/<name>/web/scene.json` |
| `GET /scenes/<name>/<file>` | files from `scenes/<name>/web/` only; raw scans, frames and training output are never served |
| `PUT /api/scenes/<name>/rooms` | body `{ rooms: [{id, name, floor, polygon: [[x, z], …]}], floors?: [{id, name}] }`; validated, then written atomically |

## Measured performance

Measurements are from the demo scene (404k splats) on this laptop's **integrated AMD Radeon 780M**, at 1536×1152 rendered pixels. The RTX 5060 was switched off, so a laptop dGPU will do better. Frame time was measured with a GPU sync after every frame.

| Quality | Orbit, mesh | Orbit, realistic | Walk, realistic |
|---|---|---|---|
| High (bloom + SMAA, 404k splats, SH 1) | 4.5 ms | 8.8 ms | 11.5 ms (p95 14.5 ms) → ~87 fps |
| Low (no post, 300k splats, SH 0) | 1.0 ms | 3.4 ms | 4.1 ms |

A real house splat will have more splats (up to 1M in the high tier), so expect High to cost roughly twice as much. Auto quality handles that case.

## Tests

```powershell
npm test            # vitest (22): walk physics, floor-plan slicing, rooms, API path safety, timeline interpolation, device filters, marker mapping
npm run typecheck   # TypeScript 7
npm run build
```

In development, `window.__spectra` exposes the stores (`store`, `live`), marker positions and the r3f state. Automated checks use it to step frames deterministically, e.g. `__spectra.r3f.setFrameloop('never'); __spectra.r3f.advance(t)`.

## Verified so far / not yet

- **Verified in the browser** (dev server, demo scene):
  - mesh mode and the dollhouse cut on both floors
  - the scan-line transition, mid-sweep and complete
  - the splat lining up exactly with the mesh, which validates Phase 1's alignment, SH rotation and `.spz` output in Spark
  - walk mode: drop-in at 1.6 m, stopping at walls, climbing the stairs to floor 1 with the room name updating
  - the room editor clicks, the save API and its traversal guard
  - the phone layout in a 375×812 touch emulation
- **Verified in the browser for Phase 3** (simulated home from `spectra-server --sim`, through `npm run dev:live` and served by the backend itself):
  - pairing by link and by the form; 401 before pairing
  - 19–20 live devices and 5 nodes; the HUD count; the new-device alert for the guest phone
  - markers in orbit, walk and realistic modes, with no splat holes from the depth-only occluder
  - the device list grouped by room; the Bluetooth details with per-node RSSI history; the Wi-Fi details with activity
  - drag-to-pin (lands as a `pin`), **Pin on map** then a floor click (landed within 2 cm of the click)
  - the timeline: replay at a past time, LIVE
  - the phone layout at 375×812; no console errors
- **Not yet**:
  - real devices: no backend has run on your LAN yet (see `backend/README.md`)
  - a real phone (30 fps target) and a real scanned house
  - mouse look and pointer lock, which were driven through the same code path with synthetic input rather than by hand. The browser pane was hidden, so animations were stepped frame by frame instead of watched live.

## What's next

- Real-world shake-down on the EliteBook: `docker compose up`, the first ESPresense nodes, a calibration pass with a few pinned tags.
- Viewer polish:
  - lazy-load Spark so mesh mode appears sooner (the bundle is 1.45 MB gzipped, mostly Spark)
  - precompute feature edges in Phase 1 for very dense scans
  - Spark `.rad` LoD streaming for splats above 1–2M
- Device layer: clustering when dozens of devices share a room; a node-coverage heat map; a per-device trail in replay.
