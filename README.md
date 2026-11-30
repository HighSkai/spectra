<p align="center">
  <img src="docs/assets/banner.png" alt="Spectra: scan a room with your iPhone, walk through it as a Gaussian splat, measure it on the LiDAR mesh" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/release-v0.4.0-31a8ff?labelColor=2b2b2b" alt="Release v0.4.0">
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-31a8ff?labelColor=2b2b2b" alt="Windows 10 and 11">
  <img src="https://img.shields.io/badge/python-3.11+-31a8ff?labelColor=2b2b2b" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/viewer-three.js%20%2B%20Spark-31a8ff?labelColor=2b2b2b" alt="three.js and Spark">
  <img src="https://img.shields.io/badge/training-gsplat-31a8ff?labelColor=2b2b2b" alt="gsplat">
  <img src="https://img.shields.io/badge/tests-60%20passing-2d9d78?labelColor=2b2b2b" alt="60 tests passing">
  <img src="https://img.shields.io/badge/runs-100%25%20local-2d9d78?labelColor=2b2b2b" alt="Runs entirely on your computer">
</p>

<p align="center">
  <b>Scan a room with your iPhone. Walk through it as a Gaussian splat. Measure it on the LiDAR mesh.</b><br>
  A desktop application that runs on your own computer: no server, no account, nothing uploaded.
</p>

<p align="center">
  <a href="#about">About</a> ·
  <a href="#features">Features</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#accuracy">Accuracy</a> ·
  <a href="#install">Install</a> ·
  <a href="#capturing">Capturing</a> ·
  <a href="#using-spectra">Using Spectra</a> ·
  <a href="#how-it-works">How it works</a>
</p>

<p align="center">
  <img src="docs/assets/screenshots/measure-3d.png" alt="The Spectra workspace: a demo house cut open with the section box, four measurements and the wall-to-wall properties" width="100%">
</p>

## About

Spectra turns one iPhone scan into two things you can use together:

- **A Gaussian splat.** A photoreal 3D capture you can orbit or walk through. Gaussian splatting reproduces surfaces,
  light and reflections far better than a textured mesh.
- **A measurable model.** Measurements are taken on the LiDAR mesh from the same scan, not on the splat. The mesh is
  in real-world units, and the splat is placed exactly on top of it.

Everything is one application on your PC:

- Import the export from your phone.
- Spectra processes it in the background, then you measure.
- A Windows GPU is only needed for the splat. You can measure on the LiDAR mesh without one.

The workspace looks and works like the tools it borrows from. There's a menu bar, an options bar for the current tool,
a tool strip, and dockable panels on the right. There's also a view cube, a section box, snapping, and a status bar
that shows the cursor position.

> [!NOTE]
> Versions up to 0.3.0 were a live home digital twin with Wi-Fi and Bluetooth device tracking on an always-on server.
> 0.4.0 replaces that with this local scan-and-measure application. The device tracking code is in the git history
> and the [v0.3.0 release](https://github.com/HighSkai/spectra/releases/tag/v0.3.0).

## Features

**Capture and processing**

- **iPhone posed capture.** Imports photos, LiDAR depth and ARKit camera poses together: 3d Scanner App's
  "All Data" export, or any nerfstudio `transforms.json`.
  - The splat is trained directly on the phone's metric poses, in the mesh's frame. There's no COLMAP step and no
    scale guess.
  - Pose layout (row- or column-major) and camera axes are detected from the data. Depth from different photos has
    to agree, so a wrong convention can't slip through.
- **Processing panel.** Each step runs in the background with progress, a log, cancel and re-run.
  - Steps: import, train (gsplat MCMC, tuned for 8 GB GPUs), check alignment, build.
  - The project opens for measuring as soon as the mesh is ready. The splat is added when training finishes.
- **Other inputs.**
  - A LiDAR mesh on its own (OBJ, GLB, PLY).
  - A mesh plus a separate walkthrough video, with COLMAP solving the video's poses and ICP aligning them.

**Viewing**

- Display modes:
  - Gaussian splat
  - Shaded LiDAR mesh with feature edges
  - Splat with a mesh wireframe on top (to check alignment)
  - X-ray
- Orbit around the point under the cursor, pan, and zoom to the cursor.
- Top, front, right and three-quarter views, plus a clickable view cube.
- **Section box.** Cuts the splat and the mesh along X, Y and Z, with one-click "cut above this floor".
- First-person walk mode with collision. Measuring tools pick at the crosshair while you walk.

**Measuring**

| Tool | Key | What it gives you |
|---|---|---|
| Distance | M | Length, plus its horizontal, Δx, Δy, Δz and slope components |
| Path | L | Total length and each segment |
| Area | A | Area of the polygon's best-fit plane, perimeter, flatness and tilt |
| Angle | G | The angle at the middle point |
| Height | H | Straight down to the surface below (one click) |
| Wall to wall | B | Distance between two fitted planes: the most precise tool for room sizes |
| Point | I | A coordinate marker |

- **Snapping**, which undoes the scan's noise where the geometry allows:
  - *fitted surface*: the click is projected onto a plane fitted to the patch around it
  - *edge*: where two fitted surfaces meet
  - *corner*: where three fitted surfaces meet, even when the LiDAR mesh has rounded it off
- **Axis lock.** X, Y or Z, or hold Shift for the nearest axis.
- **Live dimension** while you place points, and labels that move apart when they would overlap.
- **Calibration.** Measure something you know (a door frame, a tape on the floor), type its real length, and every
  length and area in the project is rescaled.
- **Uncertainty.** Every value shows an estimated ±. It combines how precisely the snap pinned each point, the scan's
  accuracy and the scale uncertainty.
- Units: mm, cm, m, inches, or feet and inches (to 1/16″). Typed lengths parse any of them.
- Rename, hide and add notes. Unlimited undo and redo, and autosave.
- Export to CSV (in your units) or JSON (everything, including fitted planes), and save the view as a PNG.

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/assets/screenshots/floor-plan.png" alt="Top view with the section box cutting the ceiling away, showing a floor plan with measurements"></td>
    <td width="50%"><img src="docs/assets/screenshots/splat.png" alt="The same measurements drawn over the Gaussian splat"></td>
  </tr>
  <tr>
    <td><sub><b>Floor plan.</b> Top view, section box cut above the ground floor. The width, depth and floor area all
    snapped exactly: 7.000 m, 8.000 m and 56.00 m².</sub></td>
    <td><sub><b>Splat view.</b> The same measurements over the Gaussian splat. They are taken on the mesh underneath,
    so the splat can be as fuzzy as it likes.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/screenshots/calibrate.png" alt="The Calibrate Scale dialog"></td>
    <td><img src="docs/assets/screenshots/new-project.png" alt="The New Project dialog with the iPhone capture option selected"></td>
  </tr>
  <tr>
    <td><sub><b>Calibration.</b> Type the real length of any measurement; every length in the project is scaled to
    match.</sub></td>
    <td><sub><b>New project.</b> Pick the phone's export (zip or folder). The mesh is found inside it, or picked
    separately.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/screenshots/processing.png" alt="The Process panel importing a capture"></td>
    <td><img src="docs/assets/screenshots/home.png" alt="The start screen with recent projects"></td>
  </tr>
  <tr>
    <td><sub><b>Processing.</b> Import, train, check alignment, build, in the background. This machine has no
    training set up, so the project opens with the mesh for measuring.</sub></td>
    <td><sub><b>Start screen.</b> Recent projects with thumbnails, the demo house, and the capture guide.</sub></td>
  </tr>
</table>

> [!NOTE]
> The screenshots show the built-in synthetic demo house and a synthetic phone export of it. Spectra hasn't been run
> on a real iPhone scan yet (see [Not verified yet](#not-verified-yet)).

## Accuracy

Measurements are taken on the LiDAR mesh, so their accuracy is the mesh's accuracy. Spectra adds as little error as
possible on top of that, and removes noise where it can. Here is what the tests show:

| Check | Result |
|---|---|
| Wall to wall across a 4 m room meshed with ±2 mm LiDAR-style noise | within **1 mm** |
| Corner snap on that noisy room (three fitted planes) | within **4 mm** of the true corner |
| Edge snap where a wall meets the floor | within **3 mm** |
| Fitted-surface snap on a noisy wall | within **1.5 mm** of the true plane |
| Photos registered to the mesh (synthetic phone export, 1 mm depth steps) | **1.4 mm** rms; camera positions to 0.01 mm |
| Demo house, clicked about 3 cm off target in the app | 7.000 m, 8.000 m, 0.750 m and 56.00 m², all exact |

The real limit is the scan itself:

- iPhone LiDAR meshes are typically within a few millimetres to a centimetre of the true surface at room range.
- ARKit's overall scale is usually within 0.3-1 %.

That's why every value carries a ± estimate:

- **Uncalibrated**, the estimate assumes 0.5 % scale uncertainty (1σ). A 7 m wall reads about ±70 mm (95 %).
- **Calibrated** against a tape-measured reference, that drops to a few millimetres.

The scan accuracy used for the estimate is a preference.

For the best results:

1. Calibrate against the longest known length you have.
2. Use **Wall to wall** for room sizes.
3. Leave **Edges** snapping on, so corners land where the walls meet rather than on the rounded LiDAR corner.

## Install

Requirements:

- **Windows 10 or 11.** The window uses Microsoft Edge WebView2, which Windows 11 already has.
- **Python 3.11+** and **Node.js 20+**.
- **For the splat:** an NVIDIA GPU with 8 GB (tested setup: RTX 5060 laptop), the CUDA toolkit and the
  Visual Studio C++ build tools.

```powershell
git clone https://github.com/HighSkai/spectra.git
cd spectra
.\setup.ps1
```

The setup script:

- creates the Python environment (`capture/.venv`, with pywebview, trimesh, numpy and scipy)
- installs the pipeline's Node tools (gltfpack, splat-transform)
- builds the interface
- adds a **Spectra** shortcut to the desktop and the Start menu

Use `-NoShortcut` to skip the shortcut. To run without it:

```powershell
.\capture\.venv\Scripts\spectra.exe
```

Splat training is a separate, larger install (about 3 GB, plus 10-20 minutes compiling the CUDA kernels):

```powershell
.\capture\scripts\setup-train.ps1 -CheckOnly
```

```powershell
.\capture\scripts\setup-train.ps1
```

Without it, Spectra still imports scans and measures on the mesh. The Process panel says when training isn't set up.

Try it without a scan: **Try the demo house** on the start screen builds a synthetic two-storey house with a mesh and
a splat in about 25 seconds.

## Capturing

You need a **LiDAR iPhone or iPad** (Pro models since the iPhone 12 Pro) and an app that exports the raw scan: photos,
LiDAR depth and camera poses. **3d Scanner App** does this with its "All Data" export. Apps that write a nerfstudio
`transforms.json` with depth work too.

1. Scan in LiDAR mode, in even light, moving slowly 0.5-3 m from surfaces.
   - Sweep the walls from floor to ceiling, including the floor and the corners.
   - Finish where you started, so the phone can correct its drift.
2. Export the raw data as a zip, and the model as OBJ. If the OBJ isn't inside the zip, you pick it separately.
3. Copy both to the PC, then **File → New Project → iPhone capture**.

The full checklist is in the app under **Help → Capturing with an iPhone**.

## Using Spectra

| | |
|---|---|
| Orbit / pan / zoom | Left-drag / right- or middle-drag / wheel |
| Tools | V navigate, M distance, L path, A area, G angle, H height, B wall to wall, I point |
| While measuring | X / Y / Z lock an axis · Shift: nearest axis · Enter or double-click finishes · Backspace removes a point · Esc cancels |
| Views | Num 7 top, Num 1 front, Num 3 right, Num 0 three-quarter · F frame all · Shift+F frame the selection |
| Display | 1 splat, 2 mesh, 3 both, 4 x-ray · S section box · W walk mode · ' grid · Tab hides the panels |
| Edit | Ctrl+Z / Ctrl+Shift+Z undo / redo · Del delete · Ctrl+K calibrate · Ctrl+E export CSV · Ctrl+, preferences |

Projects live in `Documents\Spectra`, one folder each. Measurements are saved to `measurements.json` in the project
folder as you work. Deleting a project moves it to `Documents\Spectra\.trash`; nothing is erased outright.

## How it works

```mermaid
flowchart LR
  phone["iPhone with LiDAR<br/>photos · depth · poses · mesh"] -- "zip or folder" --> import

  subgraph app["Spectra on your PC"]
    import["Import<br/>check poses, pick frames,<br/>register to the mesh"] --> train["Train splat<br/>gsplat MCMC, NVIDIA GPU"]
    train --> build["Build scene<br/>SPZ splat, meshes,<br/>scene.json"]
    import --> build
    build --> viewer["Workspace<br/>view · walk · measure"]
  end
```

**The world frame.**

- The LiDAR mesh defines it: Y up, metres, the ground floor at y = 0, walls along X and Z.
- The import step brings the phone's ARKit frame into it.
  - Usually the mesh and the photos share ARKit's frame, and only a rigid refinement is needed.
  - Otherwise the importer searches for the match.
- Training then runs with gsplat's world normalisation turned off, so the splat comes out already in place.

**Picking.**

- Clicks are ray-cast against the full-resolution mesh through a BVH, never against the simplified display mesh.
- Snaps fit planes to the triangles around the click. The search radius grows until there is enough surface to fit.
  - Corners are the intersection of three planes; edges of two.
  - A fitted point's uncertainty comes from the plane's residual.

**The app.**

- `spectra` starts a small HTTP server on 127.0.0.1 and opens it in a native window (pywebview on Edge WebView2).
- Only this computer can connect.
- Every request needs a per-launch token, held in a SameSite cookie, and the server checks the Host header too. A web
  page from elsewhere can't reach the projects.
- Files are written only to paths you chose in a save dialog.

Processing steps are the same `spectra-capture` commands you can run yourself:

```powershell
spectra-capture import --scene "C:\Scans\living-room" --input "Living room.zip"
```

```powershell
spectra-capture train --scene "C:\Scans\living-room" --preset quick
```

```powershell
spectra-capture web --scene "C:\Scans\living-room"
```

[capture/README.md](capture/README.md) covers the pipeline, the training presets and the other capture routes.
[docs/decisions.md](docs/decisions.md) lists the library choices.

## Tech stack

| Part | Built with |
|---|---|
| Application | Python, pywebview (Edge WebView2), a standard-library HTTP server |
| Processing | numpy, scipy, trimesh, Pillow; gsplat for training; COLMAP for the video route; gltfpack and splat-transform |
| Workspace | React 19, three.js, react-three-fiber, drei, Spark (splats), three-mesh-bvh, zustand |

## Repository layout

```
setup.ps1        one-step install (calls capture/scripts/setup.ps1)
capture/         Python package spectra_capture: the app (app/) and the processing pipeline
  src/spectra_capture/app/   window, local server, projects, background jobs
  src/spectra_capture/       import (posed.py), mesh, frames, colmap, train, align, web
  scripts/                   setup.ps1, setup-train.ps1
viewer/          the workspace UI (React + three.js), built into viewer/dist
docs/            decisions, logo, banner and screenshots
```

## Testing

| Suite | Tests | Covers |
|---|---|---|
| Capture and app (`capture/`, pytest) | 36 | posed import, matrix layouts, axis detection, registration and camera positions against ground truth, zip safety, the COLMAP model, the pycolmap fix, the app server's access control, projects, jobs and measurements, plus the 0.3 pipeline tests |
| Workspace (`viewer/`, vitest) | 24 | units and parsing, plane fitting, plane intersections, areas, every measurement type, calibration, CSV export, snapping on a noisy scan, the section box, walk physics |

```powershell
.\capture\.venv\Scripts\python.exe -m pytest -q capture\tests
```

```powershell
npm --prefix viewer test
```

## Not verified yet

- **A real iPhone export.**
  - The 3d Scanner App reader follows that app's documented "All Data" layout. It was tested against synthetic exports
    in both matrix layouts and both axis conventions, and it checks its guesses against the data.
  - The first real export is still the real test, and the import log reports what it detected.
- **Training.** gsplat hasn't run on this machine yet: the training environment isn't installed, and the dGPU was in
  Eco mode.
  - The dataset Spectra writes was loaded with gsplat's own COLMAP reader.
  - That reader needed a fix to read binary models on Windows, which Spectra applies automatically.
- **Other systems.** Only Windows has been tried. The Python and web code is portable, but the setup scripts and the
  native window are Windows-first.

## Roadmap

- [x] Local application with native window, projects and background processing
- [x] Posed iPhone import, splat training on phone poses, measuring with plane-fit snapping and calibration
- [ ] First real iPhone scan end to end (import, train, measure, compare with a tape)
- [ ] Measure directly on the splat where the mesh has holes (glass, mirrors)
- [ ] Orthographic views and a printable floor plan export (PDF / DXF)
- [ ] A self-contained installer (no Python or Node needed)

## License

This is a private repository. No open-source license has been chosen, so all rights are reserved by default.
