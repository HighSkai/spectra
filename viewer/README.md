# Spectra workspace (viewer)

The interface of the Spectra app: React 19 + react-three-fiber + [Spark](https://sparkjs.dev) for the Gaussian
splat and three-mesh-bvh for picking. It is built into `viewer/dist`, which the app's local server shows in the
Spectra window. See the [main README](../README.md) for what it does and how to use it.

## Develop

```powershell
# terminal 1: the app server without the session token, on port 47821
..\capture\.venv\Scripts\spectra.exe --dev --projects ..\scenes\dev-projects

# terminal 2: vite with hot reload, forwarding /api and /p to the app server
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. `SPECTRA_APP=http://127.0.0.1:<port>` points vite at another app server. In
development the stores are on `window.__stores` (and `window.__spectra` once a scene is open) for automated checks.

```powershell
npm run build       # type-check + production build into dist/ (what the app serves)
npm test            # vitest: measurement maths, units, snapping, walk physics
```

## Layout

| Folder | What |
|---|---|
| `src/ui/` | The workspace: menu bar, options bar, tool strip, panels, status bar, view cube, start screen, dialogs |
| `src/three/` | Everything in the canvas: the mesh (`Model`), splat (`Splats`), picking and snapping (`MeasureMesh`, `Picker`), measurement drawing, orbit and walk navigation |
| `src/lib/` | Pure logic with tests: measurement maths and uncertainty (`measure.ts`), units (`units.ts`), CSV/JSON export, walk collision |
| `src/state/` | zustand stores: app (projects, jobs, preferences), view (scene, layers, section box), measure (document, tools, undo) |
| `src/commands.ts` | Every user action, shared by menus, the tool strip and keyboard shortcuts |

## Notes

- **Picking** always uses the full-resolution LiDAR mesh (`assets.measure` in `scene.json`), never the simplified
  display mesh. Snaps fit planes to the triangles around the click, growing the search radius until there is enough
  surface; corners and edges are plane intersections.
- **Measurements** are stored in world coordinates (metres) in the project's `measurements.json`. Calibration is a
  single scale factor applied to lengths and areas when they are shown or exported; coordinates are never rescaled.
- **Colours** follow image-editor conventions: neutral greys for the chrome, blue (`#1473e6`) for selection and
  focus, and `#31a8ff` for measurements. Tokens are in `src/styles/tokens.css`.
