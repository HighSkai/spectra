# Changelog

## 0.5.3 (2026-12-01)

Fixes training that fell apart and then ran out of GPU memory on a real scan.

### The cause

On a fast, blurry real scan, the full training preset can fall apart. The splat's Gaussians fade out more and more:
57,000 at step 1,900, all 1.2 million by step 5,800. The trainer keeps adding large new ones until it runs out of
the GPU's 8 GB.

It happens by chance:
- 3 of 5 runs of the same scan fell apart.
- Two of those trained on datasets identical up to where the room sits in space.
- 0.5.2's drift correction of the photo poses made it more likely: the photos agree with the phone's own poses, not
  with poses moved to make the depth agree.
- The quick preset never fell apart.

### Fixes

- **Training that falls apart is caught.** Once more than 20% of the Gaussians fade out, five checks in a row, from
  step 2,500, training stops. Healthy runs stay under 5%. It then finishes with the quick preset, instead of
  crashing much later.
- Drift correction is for the mesh only. The splat trains on the phone's own poses again.
- Drift correction turns frames only about the vertical. Tilt can't drift (the phone keeps gravity), and letting it
  vary fitted depth noise with up to 4 degrees of invented tilt.
- If the GPU runs out of memory, training restarts on half-size photos, then with the lighter `6gb` preset.
  - `spectra-capture train --data-factor 2` trains on half-size photos directly.
  - The smaller copies are written as `posed/images_2`, which gsplat needs; a re-import removes old ones.

To fix a project that failed: click **Re-run** next to **Import capture** in its Process panel. That re-imports the
scan and trains again.

82 tests passing: 58 capture and app, 24 workspace.

## 0.5.2 (2026-11-30)

**Drift correction.** A phone's tracking drifts during a scan. Back at a wall it saw half a minute earlier, it may place
it a few centimetres off, and the wall came out twice in the mesh. Spectra now corrects that before building the
mesh.

- Each moment's LiDAR depth is matched to surfaces seen at least 2 seconds earlier.
- One least-squares solve over the whole scan then gives a smooth correction: a small shift and turn per moment.
  Each surface only constrains the direction it faces, and the start of the scan is the reference.
- The corrected poses are used for the mesh and for the photos the splat is trained on.
- On two real iPhone scans, frames far apart in time went from disagreeing by 44-52 mm to 11-12 mm (nearby frames:
  7-10 mm to 4-6 mm). Doubled walls come out single.
- On a synthetic scan with drift added (6 cm and 1 degree by the end), the cameras come back to within about 1 cm.
- It adds about 30 s to an import. `spectra-capture import --keep-poses` skips it.

79 tests passing: 55 capture and app, 24 workspace.

## 0.5.1 (2026-11-30)

Spectra now reads **Stray Scanner** exports, a free iPhone app, and builds the LiDAR mesh from the depth, so a scan
needs no other app or export. This is also the first release tested on real iPhone scans.

### Stray Scanner

- **File → New Project → iPhone capture** takes a Stray Scanner scan (.zip or folder): `rgb.mp4`, `depth/`,
  `confidence/` and `odometry.csv`.
- The video is decoded with PyAV (new dependency). A frame is kept each time the phone has moved 3 cm or turned 3
  degrees, the sharpest of those in between. A minute of 1920 x 1440 HEVC is read in about 30 s.
- It uses ARKit's intrinsics for each frame (the focal length changes as the camera refocuses).

### Mesh from depth

- Any posed capture without a mesh gets one built from its depth maps (`fusion.py`):
  - TSDF fusion on 1.5 cm voxels, then surface nets.
  - Rays about one voxel apart, with depth interpolated within each surface but not across edges.
- Tested on an exact sphere (0.2 mm at 2 cm voxels) and on a synthetic room (a few mm against the true walls).
- A capture whose passes disagree (tracking drift) gets a warning with the size of the disagreement.

### Fixes

- A second copy of Spectra no longer shares the first one's port on Windows. It gets its own.

### Tests

78 passing: 54 capture and app (5 new: Stray import against ground truth, odometry formats, missing depth, surface
nets, the port fix), 24 workspace.

## 0.5.0 (2026-11-30)

Spectra now installs with one installer and keeps itself up to date.

### Installer

- `Spectra-win-Setup.exe` installs Spectra for your Windows user in a few seconds.
  - No administrator prompt, and no Python, Node.js or command line.
  - Start menu and desktop shortcuts, and an entry in Apps & features. A portable zip is published too.
- Built with PyInstaller and packed with Velopack (`packaging\build.ps1`). It bundles:
  - Python and the libraries
  - the viewer
  - Node.js with gltfpack and splat-transform
  - uv for the training setup
- `Spectra.exe` is the window; `spectra-capture.exe` runs each processing step.

### Updates

- Spectra checks GitHub for a new release 15 seconds after it starts, then every 6 hours, and downloads it in the
  background. Delta packages mean only the changed files are downloaded where possible.
- A **Restart to update** button appears in the menu bar. An update that is downloaded but not yet installed goes in
  when Spectra closes.
- **Help → Check for Updates** shows the installed version, the new version's size and release notes, and
  Download / Restart and Update buttons. **Preferences → Updates** turns the automatic checks off.
- Spectra won't restart to update while processing runs. A source checkout only reports new releases.

### Training setup

- **Process → Set Up GPU Training** runs `setup-train.ps1` in a console window, also from the installed app (with
  its bundled uv and `spectra-capture patch-gsplat`).
- The installed app trains in `%LOCALAPPDATA%\SpectraTraining`. That's outside the install folder, which updates
  replace and a reinstall wipes. Uninstalling removes this default folder.
- **Preferences → GPU training** can point Spectra at another training folder, such as a source checkout's
  `capture` folder.
- `setup-train.ps1` takes `-Root`, `-Uv` and `-AppCli`.

### App

- **File → Exit** (Ctrl+Q).
- `spectra --no-open` prints the session link, as a Jupyter server does.
- Dropped connections no longer write tracebacks to the log.

### Tests

73 passing: 49 capture and app (11 new, for the updater, the installed app's layout and the new routes), 24
workspace. The real installer was also tested end to end against a local update feed:

- install
- automatic check and a 1.1 MB delta update
- restart to update
- install on close, from the window and from File → Exit
- reinstall and uninstall

## 0.4.1 (2026-11-30)

Splat training now installs and runs on Windows 11 with CUDA 13, verified end to end on an RTX 5060 laptop: from the
app's Process panel and from the command line.

### Training setup

- `setup-train.ps1`:
  - keeps uv's Python in `capture/.python` and gsplat's compiled kernels in `capture/.torch-extensions`, so the
    training environment is self-contained and unaffected by sandboxed hosts that redirect `%APPDATA%`
  - finds `uv` in `capture/.venv` (`pip install uv`, no installer needed)
  - adds `-WithoutGpu` for laptops in Eco mode
  - builds the kernels exactly as training uses them, so the first training run doesn't rebuild them
- Windows build fixes, applied by the setup script and before each `train`:
  - `/Zc:preprocessor` for CUDA 13's headers
  - MSVC flags for gsplat's JIT build
  - matching `const` in two gsplat kernel instantiations (LNK2019)
  - the training venv on PATH for `ninja`

### Workspace

- Measurement labels stayed put only while the view was centred on the world origin. The label layer is now pinned
  to the canvas.

### Docs and demo data

- The synthetic iPhone export walks a second loop that looks across the room and down at the floor, so its trained
  splat has no gaps.
- New README images: a gsplat-trained living room, the splat with the mesh wireframe, measuring on the mesh, training
  in progress; a new banner; performance figures from the reference laptop.

### Tests

62 passing: 38 capture and app, 24 workspace.

## 0.4.0 (2026-11-30)

Spectra is now a local scan-and-measure application. It needs an iPhone to capture and one computer to process,
view and measure; there is no server or always-on machine any more.

### Removed

- The live device layer: Wi-Fi discovery, ESPresense Bluetooth positioning, NetPulse and Sinkhole integrations, the
  FastAPI backend, Docker Compose and Mosquitto. They remain in the git history and the v0.3.0 release.
- Rooms, the minimap, the compass, the scan-line transition, bloom and the phone touch controls.

### Added

- **The Spectra app** (`spectra`): a native window (pywebview on Edge WebView2) around a local server bound to
  127.0.0.1, with a per-launch session token, a Host check, and file writes only to paths chosen in a save dialog.
  Start screen with recent projects and thumbnails; projects in `Documents\Spectra`; deleting moves to `.trash`.
- **Posed capture import** (`spectra-capture import`): 3d Scanner App "All Data" and nerfstudio `transforms.json`;
  matrix layout and camera axes detected from the data; sharp-frame selection; LiDAR point cloud; registration to the
  mesh (rigid ICP + point-to-plane); a COLMAP dataset in the world frame.
- **Training on phone poses** in metres (`--no-normalize-world-space`), so the splat needs no alignment.
- **Background processing** with progress, logs, cancel and re-run, one step per subprocess.
- **The workspace**, rebuilt in an image-editor / CAD style: menu bar, options bar, tool strip, Layers /
  Measurements / Properties / Process panels, status bar with cursor coordinates, view cube, section box, splat /
  mesh / both / x-ray display, standard views, orbit at cursor.
- **Measuring**: distance, path, area, angle, height, wall to wall (plane to plane) and point. Fitted-surface, edge
  and corner snapping by plane fitting; axis lock; live dimensions; decluttered labels; scale calibration; a ±
  uncertainty on every value; units from millimetres to feet and inches; undo/redo; autosave; CSV/JSON export; PNG
  screenshots.
- `setup.ps1` installs everything and adds a Spectra shortcut; `spectra-capture demo-capture` writes a synthetic
  phone export for trying the import.
- New logo, icon, banner and screenshots.

### Fixed

- gsplat's trainer couldn't read COLMAP models on Windows (its pycolmap fork unpacks 8-byte counts as 4-byte
  `struct` "L", and builds `np.uint64(-1)`, which numpy 2 rejects). `train` now patches the training venv's copy.

### Tests

60 passing: 36 capture and app (pytest), 24 workspace (vitest).

## 0.3.0 (2026-11-28)

The first tagged release, covering all three phases. Everything below has been tested against the synthetic demo house
and the built-in simulator. Nothing has run on a real scan, a real LAN or real ESPresense nodes yet.

### Phase 3: devices and backend

- **Backend** (`backend/`, `spectra-server`):
  - FastAPI with a live WebSocket feed, SQLite history and Docker Compose with Mosquitto.
  - It serves the viewer and scene files itself.
- **Wi-Fi discovery:**
  - Passive ARP, DHCP broadcasts, mDNS and SSDP, with IEEE vendor lookup.
  - Gated on `SPECTRA_SUBNET`, with a check that pauses active scanning if the gateway's MAC changes.
- **Bluetooth:**
  - ESPresense over MQTT, with grouping by advertisement fingerprint for devices that rotate their MAC.
  - Unidentified devices are clearly marked.
- **Positioning:**
  - Robust weighted trilateration, room confinement and an adaptive Kalman filter.
  - Floor hysteresis and room-level fallback.
  - Node calibration from pinned devices.
- **Integrations:**
  - NetPulse: CSV export and alert webhook.
  - Sinkhole: DNS activity, plus a proposed per-device block protocol (`docs/sinkhole-protocol.md`).
- **Security:** LAN/VPN-only client check, host allowlist, browser pairing key, same-origin WebSockets, rate-limited
  pairing and a cut-down container.
- **Viewer:**
  - Device orbs (cyan Wi-Fi, violet BLE) with signal rings, traffic pulse and idle dimming.
  - Drag-to-pin, a details panel with a signal chart, and Block in Sinkhole.
  - New-device alerts, a 24-hour timeline, and a devices list with filters.
- **Simulator** (`spectra-server --sim`): a whole simulated home on the demo scene for development without a network.

### Phase 2: viewer

- React + react-three-fiber + Spark viewer with a LiDAR mesh mode and a Gaussian-splat realistic mode, joined by a
  scan-line transition.
- Orbit (dollhouse) and first-person walk with three-mesh-bvh collision, on desktop and touch.
- HUD with room and floor, compass, minimap, room editor, settings and automatic quality.

### Phase 1: capture pipeline

- `spectra-capture`: LiDAR mesh to world frame with floor detection, video frame extraction, COLMAP poses, gsplat
  training presets for 8 GB GPUs, splat alignment (automatic or point pairs), and web export (gltfpack + SPZ).
- Synthetic demo house for testing the pipeline without a scan.

### Tests

77 in total: 23 capture, 32 backend, 22 viewer.
