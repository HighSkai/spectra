<p align="center">
  <img src="docs/assets/banner.png" alt="Spectra: scan a room with your iPhone, walk through it as a Gaussian splat, measure it on the LiDAR mesh" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/release-v0.5.3-31a8ff?labelColor=2b2b2b" alt="Release v0.5.3">
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-31a8ff?labelColor=2b2b2b" alt="Windows 10 and 11">
  <img src="https://img.shields.io/badge/python-3.11+-31a8ff?labelColor=2b2b2b" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/viewer-three.js%20%2B%20Spark-31a8ff?labelColor=2b2b2b" alt="three.js and Spark">
  <img src="https://img.shields.io/badge/training-gsplat-31a8ff?labelColor=2b2b2b" alt="gsplat">
  <img src="https://img.shields.io/badge/tests-82%20passing-2d9d78?labelColor=2b2b2b" alt="82 tests passing">
  <img src="https://img.shields.io/badge/runs-100%25%20local-2d9d78?labelColor=2b2b2b" alt="Runs entirely on your computer">
</p>

<p align="center">
  <b>Scan a room with your iPhone. Walk through it as a Gaussian splat. Measure it on the LiDAR mesh.</b><br>
  A desktop application that runs on your own computer: no server, no account, nothing uploaded.
</p>

<p align="center">
  <a href="https://github.com/HighSkai/spectra/releases/latest/download/Spectra-win-Setup.exe"><img src="https://img.shields.io/badge/Download-Spectra%20for%20Windows-1473e6?style=for-the-badge&labelColor=2b2b2b" alt="Download Spectra for Windows"></a>
</p>

<p align="center">
  <a href="#about">About</a> ·
  <a href="#features">Features</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#accuracy">Accuracy</a> ·
  <a href="#performance">Performance</a> ·
  <a href="#install">Install</a> ·
  <a href="#updates">Updates</a> ·
  <a href="#capturing">Capturing</a> ·
  <a href="#using-spectra">Using Spectra</a> ·
  <a href="#how-it-works">How it works</a>
</p>

<p align="center">
  <img src="docs/assets/screenshots/living-room-splat.png" alt="The Spectra workspace: a Gaussian splat trained with gsplat, cut open with the section box, with four measurements taken on the LiDAR mesh underneath" width="100%">
</p>

<table>
  <tr>
    <th width="33%">Capture</th>
    <th width="33%">Train</th>
    <th width="33%">Measure</th>
  </tr>
  <tr>
    <td>One LiDAR scan with an iPhone. Photos, depth and the phone's camera poses come out of a single export.</td>
    <td>gsplat on your NVIDIA GPU, directly on the phone's poses. A quick splat of one room takes about 6 minutes.</td>
    <td>On the LiDAR mesh, with plane-fit snapping, scale calibration and a ± on every value.</td>
  </tr>
</table>

## About

Spectra turns one iPhone scan into two things you can use together:

- **A Gaussian splat.** A photoreal 3D capture you can orbit or walk through. Gaussian splatting reproduces surfaces,
  light and reflections far better than a textured mesh.
- **A measurable model.** Measurements are taken on the LiDAR mesh from the same scan, not on the splat. The mesh is
  in real-world units, and the splat is placed exactly on top of it.

Everything is one application on your PC:

- Install it with one installer. It keeps itself up to date.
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

- **iPhone posed capture.** Imports video or photos, LiDAR depth and ARKit camera poses together:
  - **Stray Scanner** (free): its video is decoded and the sharpest frames are kept.
  - 3d Scanner App's "All Data" export.
  - Any nerfstudio `transforms.json`.
- **A mesh from the LiDAR depth** when the export has none, as with Stray Scanner.
  - Every depth map is fused into one surface on 1.5 cm voxels, averaging hundreds of readings per point.
  - Surface nets then extract smooth, even triangles to measure on.
- **Drift correction.** A phone's tracking drifts: coming back to a wall half a minute later, it may place it a few
  centimetres off, and the wall comes out twice.
  - Spectra matches each moment's LiDAR depth against surfaces seen earlier, then solves for one smooth correction
    over the whole scan (a pose graph). Each correction is a small shift and a turn about the vertical. Tilt can't
    drift, because the phone keeps gravity.
  - Only the mesh uses the corrected poses. The splat trains on the phone's own poses, which are what the photos
    agree with.
  - On two real scans, frames far apart in time went from disagreeing by 44-52 mm to 14-16 mm.
- **Training that copes.**
  - If the GPU runs out of memory, training restarts on half-size photos, then with fewer Gaussians.
  - If training starts falling apart (Gaussians fading out, which can happen by chance with a fast, blurry scan), it
    stops early and finishes with the quick preset instead of crashing much later.
- **Phone poses, checked.**
  - The splat is trained directly on the phone's metric poses, in the mesh's frame. There's no COLMAP step and no
    scale guess.
  - Pose layout (row- or column-major) and camera axes are detected from the data. Depth from different photos has
    to agree, so a wrong convention can't slip through.
- **Processing panel.** Each step runs in the background with progress, a log, cancel and re-run.
  - Steps: import, train, check alignment, build.
  - The project opens for measuring as soon as the mesh is ready. The splat is added when training finishes.
- **Splat training** with gsplat's MCMC strategy, which keeps a hard cap on the number of Gaussians, so it fits in
  8 GB of video memory.
  - Presets: `quick` (7,000 steps, a preview in minutes), `8gb` (30,000 steps, the default) and `6gb`.
  - The splat is trained in the mesh's frame and in metres, so it needs no alignment afterwards.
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

**The application**

- **One installer.** `Spectra-win-Setup.exe` installs Spectra for your Windows user in a few seconds.
  - No administrator prompt, and no Python or Node.js to install.
  - It adds Start menu and desktop shortcuts and an entry in Apps & features.
- **Automatic updates.** Spectra downloads new releases in the background, only the changed files where it can. An
  update installs when you restart from the notice in the menu bar, or when you close Spectra.
- **Training setup from the app.** **Process → Set Up GPU Training** installs PyTorch and gsplat into their own folder,
  which updates leave alone.

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/assets/screenshots/trained-splat.png" alt="A Gaussian splat of a living room trained with gsplat, cut open with the section box"></td>
    <td width="50%"><img src="docs/assets/screenshots/splat-mesh-overlay.png" alt="The splat with the LiDAR mesh wireframe drawn over it"></td>
  </tr>
  <tr>
    <td><sub><b>Trained splat.</b> 374k Gaussians from 144 phone photos and 7,000 gsplat steps (6 minutes on an RTX
    5060). The section box cuts the ceiling away.</sub></td>
    <td><sub><b>Splat + mesh.</b> The LiDAR mesh as a wireframe over the splat. They line up with no alignment step,
    because the splat was trained on the phone's poses.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/screenshots/mesh-measure.png" alt="The same room as a shaded LiDAR mesh with measurements"></td>
    <td><img src="docs/assets/screenshots/floor-plan.png" alt="Top view of the demo house as a floor plan with measurements"></td>
  </tr>
  <tr>
    <td><sub><b>Measuring on the mesh.</b> Room width (wall to wall), depth (edge to edge), table height and floor
    area, each clicked a few centimetres off and snapped to exactly 7.000 m, 8.000 m, 0.750 m and 56.00 m².</sub></td>
    <td><sub><b>Floor plan.</b> Top view of the two-storey demo house, cut above the ground floor.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/screenshots/processing.png" alt="The Process panel 15 percent into training a splat"></td>
    <td><img src="docs/assets/screenshots/calibrate.png" alt="The Calibrate Scale dialog"></td>
  </tr>
  <tr>
    <td><sub><b>Processing.</b> A full 30,000-step training run started from the Process panel, 15 % in, with progress
    read from the trainer.</sub></td>
    <td><sub><b>Calibration.</b> Type the real length of any measurement; every length and area in the project is
    scaled to match.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/screenshots/new-project.png" alt="The New Project dialog with the iPhone capture option selected"></td>
    <td><img src="docs/assets/screenshots/home.png" alt="The start screen with three recent projects"></td>
  </tr>
  <tr>
    <td><sub><b>New project.</b> Pick the Stray Scanner scan (zip or folder). Spectra builds the mesh from its LiDAR
    depth, so there's nothing else to pick.</sub></td>
    <td><sub><b>Start screen.</b> Recent projects with thumbnails, the demo house and the capture guide.</sub></td>
  </tr>
</table>

> [!NOTE]
> The screenshots use synthetic data: the built-in demo house, and a simulated iPhone export of its living room (144
> photos with LiDAR depth and camera poses). The splats are real gsplat training runs on that export. Spectra hasn't
> been run on a real iPhone scan yet (see [Not verified yet](#not-verified-yet)).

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
| Splat trained on the phone's poses (gsplat, 7,000 steps), with no alignment step | lands on the mesh: identity transform, scale 1.0000 |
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

## Performance

Measured on the reference laptop: an ASUS ROG Zephyrus G14 with an RTX 5060 Laptop GPU (8 GB), Windows 11, CUDA 13.5.
The data is the simulated living-room export (144 photos at 384×288).

| Step | Time |
|---|---|
| Import the capture: check poses, pick frames, register to the mesh | 9 s |
| Train, `quick` preset (7,000 steps, up to 400k Gaussians) | 6 min |
| Train, `8gb` preset (30,000 steps, up to 1.2M Gaussians) | about 20 min (25 steps per second, measured on a 72-photo scan) |
| Build the scene (cleaned splat as SPZ, meshes) | 13 s |
| Compile gsplat's CUDA kernels (once, during setup) | about 3 min |

Real phone photos are larger (up to 1600 px on the long side after import), so expect training to take a few times
longer. The workspace runs at the display's refresh rate with the splat, the mesh and the measurements on screen.

## Install

**Download [Spectra-win-Setup.exe](https://github.com/HighSkai/spectra/releases/latest/download/Spectra-win-Setup.exe)** from the latest release and run it. It installs for your
Windows user in a few seconds, with Start menu and desktop shortcuts.

- **Windows 10 or 11, 64-bit.** The window uses Microsoft Edge WebView2, which Windows 11 already has.
- **For the splat:** an NVIDIA GPU with 8 GB (tested: RTX 5060 laptop), the CUDA toolkit 12.8 or newer, and the
  Visual Studio C++ build tools. Without them, Spectra still imports scans and measures on the LiDAR mesh.

> [!NOTE]
> The installer isn't code-signed yet, so Windows SmartScreen may warn the first time you run it. Choose
> **More info → Run anyway**.

**GPU training.** Choose **Process → Set Up GPU Training**. A console window checks the prerequisites, then:

- installs PyTorch and gsplat into `%LOCALAPPDATA%\SpectraTraining` (about 3 GB of downloads)
- compiles gsplat's CUDA kernels (about 3 minutes)
- applies the fixes gsplat needs on Windows with MSVC and CUDA 13

To reuse the training setup of a source checkout instead, point **Preferences → GPU training** at its `capture`
folder.

Try it without a scan: **Try the demo house** on the start screen builds a synthetic two-storey house with a mesh and
a splat in about 25 seconds.

| What | Where |
|---|---|
| The app | `%LOCALAPPDATA%\Spectra` (replaced by each update) |
| Training environment | `%LOCALAPPDATA%\SpectraTraining` |
| Projects | `Documents\Spectra`, one folder each |
| Preferences | `%APPDATA%\Spectra` |

To uninstall, use **Settings → Apps**. That removes the app and the default training environment. Your projects stay.

### Updates

- **Checking.** Spectra looks for a new release 15 seconds after it starts, then every 6 hours while it's open.
- **Downloading.** It downloads the update in the background. Where it can, that's only the files that changed: a
  few MB instead of the full 160.
- **Installing.** A **Restart to update** button appears in the menu bar. Restart now, or keep working: the update
  installs when you close Spectra.
- **Help → Check for Updates** checks now and shows the release notes. **Preferences → Updates** turns the automatic
  checks off.
- Updates never touch your projects, preferences or the training environment.
- Spectra won't restart to update while processing runs, so a training run isn't cut off.

### From source

Requirements: Windows 10 or 11, Python 3.11+ and Node.js 20+. The GPU requirements for training are the same.

```powershell
git clone https://github.com/HighSkai/spectra.git
cd spectra
.\setup.ps1
```

The setup script:

- creates the Python environment (`capture/.venv`, with pywebview, trimesh, numpy and scipy)
- installs the pipeline's Node tools (gltfpack, splat-transform)
- builds the interface
- adds a **Spectra** shortcut to the desktop and the Start menu (`-NoShortcut` skips it)

Training then installs into `capture\` (`.venv-train`, `.python`, `third_party\gsplat`, `.torch-extensions`):

```powershell
.\capture\scripts\setup-train.ps1 -CheckOnly
```

```powershell
.\capture\scripts\setup-train.ps1
```

On laptops that switch the GPU off (Eco mode), `-WithoutGpu` installs everything and skips the GPU test. A source
checkout can't update itself. It tells you when there's a new release; update it with `git pull`, then `.\setup.ps1`.

### Building the installer

```powershell
.\packaging\build.ps1
```

The build script:

1. builds the viewer
2. freezes the app with PyInstaller: Python and the libraries, plus Node.js with the pipeline's two Node tools, and
   uv for the training setup (about 360 MB unpacked)
3. checks that the result runs
4. packs `releases\Spectra-win-Setup.exe` and the update packages with Velopack

It needs the .NET SDK for Velopack's `vpk` tool, which is pinned in `dotnet-tools.json`.

```powershell
.\packaging\release.ps1 -Notes docs\releases\0.5.0.md -Title "Spectra 0.5.0"
```

The release script publishes the GitHub release that installed copies update from. It also builds a small delta
package from the previous release.

## Capturing

You need a **LiDAR iPhone or iPad** (Pro models since the iPhone 12 Pro) and an app that saves the raw scan: the camera
images, LiDAR depth and camera poses.

- **[Stray Scanner](https://apps.apple.com/app/id1557051662)** is recommended. It's free and open source, and Spectra
  builds the mesh from its depth, so there's nothing else to export.
- 3d Scanner App's "All Data" export (with the model as OBJ) also works, as do apps that write a nerfstudio
  `transforms.json` with depth.

1. In Stray Scanner, record while walking the room slowly, 0.5-3 m from surfaces, in even light.
   - Sweep the walls from floor to ceiling, including the floor and the corners.
   - Finish where you started, so the phone can correct its drift.
   - A minute or two per room is plenty.
2. Each scan is a folder. In the Files app, long-press it and choose **Compress**, then AirDrop or save the `.zip`
   to the PC.
3. **File → New Project → iPhone capture**, and pick the `.zip`.

The full checklist is in the app under **Help → Capturing with an iPhone**.

## Using Spectra

| | |
|---|---|
| Orbit / pan / zoom | Left-drag / right- or middle-drag / wheel |
| Tools | V navigate, M distance, L path, A area, G angle, H height, B wall to wall, I point |
| While measuring | X / Y / Z lock an axis · Shift: nearest axis · Enter or double-click finishes · Backspace removes a point · Esc cancels |
| Views | Num 7 top, Num 1 front, Num 3 right, Num 0 three-quarter · F frame all · Shift+F frame the selection |
| Display | 1 splat, 2 mesh, 3 both, 4 x-ray · S section box · W walk mode · ' grid · Tab hides the panels |
| Edit | Ctrl+Z / Ctrl+Shift+Z undo / redo · Del delete · Ctrl+K calibrate · Ctrl+E export CSV · Ctrl+, preferences · Ctrl+Q exit |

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
- The installed app is the same code frozen with PyInstaller. `Spectra.exe` is the window; `spectra-capture.exe`
  runs each processing step. Velopack installs it and applies updates.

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
| Installer and updates | PyInstaller, Velopack (installer, delta updates from GitHub releases) |

## Repository layout

```
setup.ps1        one-step install (calls capture/scripts/setup.ps1)
capture/         Python package spectra_capture: the app (app/) and the processing pipeline
  src/spectra_capture/app/   window, local server, projects, background jobs
  src/spectra_capture/       import (posed.py), mesh, frames, colmap, train, align, web
  scripts/                   setup.ps1, setup-train.ps1
viewer/          the workspace UI (React + three.js), built into viewer/dist
packaging/       the installed app: PyInstaller spec, build.ps1 (installer), release.ps1 (GitHub release)
docs/            decisions, logo, banner and screenshots
```

## Testing

| Suite | Tests | Covers |
|---|---|---|
| Capture and app (`capture/`, pytest) | 58 | training retries (out of GPU memory, falling apart), drift correction against injected drift, Stray Scanner import (video, odometry, a mesh built from depth, checked against the true room and camera path), surface extraction on an exact sphere, posed import, matrix layouts, axis detection, registration and camera positions against ground truth, zip safety, the COLMAP model, the Windows build fixes for gsplat and pycolmap, the app server's access control, projects, jobs and measurements, the updater (check, download, restart, install on close, automatic checks), the installed app's file layout, plus the 0.3 pipeline tests |
| Workspace (`viewer/`, vitest) | 24 | units and parsing, plane fitting, plane intersections, areas, every measurement type, calibration, CSV export, snapping on a noisy scan, the section box, walk physics |

```powershell
.\capture\.venv\Scripts\python.exe -m pytest -q capture\tests
```

```powershell
npm --prefix viewer test
```

## Not verified yet

- **Measurements against a tape on a real scan.** Two real Stray Scanner scans of a bedroom (iPhone, 34 and 44
  seconds) went through the whole pipeline:
  - **Import:** about 2.5 minutes. The poses agree with the LiDAR depth to 1.1-1.3 cm.
  - **Mesh:** 620,000-730,000 triangles, built from 880-1,000 depth maps.
  - **Training:** a quick 7,000-step splat in 7 minutes. It landed on the mesh with an identity transform.

  The phone's tracking drifted by 4-8 cm between passes over the same walls, so some walls came out doubled. Drift
  correction for the mesh brings frames far apart in time from 44-52 mm of disagreement down to 14-16 mm. Those scans
  were quick and handheld from one spot; a slow loop around the room drifts less.
- **3d Scanner App's real export.** Its reader follows that app's documented "All Data" layout and was tested on
  synthetic exports in both matrix layouts and both axis conventions.
- **Other systems.** Only Windows has been tried. The Python and web code is portable, but the setup scripts and the
  native window are Windows-first.

## Roadmap

- [x] Local application with native window, projects and background processing
- [x] Posed iPhone import, splat training on phone poses, measuring with plane-fit snapping and calibration
- [x] GPU training verified on Windows 11 (RTX 5060, CUDA 13.5), installed by one script
- [x] Real iPhone scans end to end with Stray Scanner (import, mesh from depth, training)
- [x] Correct the phone's tracking drift before building the mesh
- [ ] Compare measurements on a real scan with a tape
- [ ] Measure directly on the splat where the mesh has holes (glass, mirrors)
- [ ] Orthographic views and a printable floor plan export (PDF / DXF)
- [x] Installer with automatic updates (no Python or Node needed)
- [ ] A code-signed installer (no SmartScreen warning)

## License

No open-source license has been chosen, so all rights are reserved by default.
