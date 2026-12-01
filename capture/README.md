# Spectra processing pipeline

`spectra_capture` is the engine behind the Spectra app: it turns a phone scan into a project folder the workspace
opens. The app runs these steps in the background, and every step is also a `spectra-capture` command you can run
yourself. There are three routes in:

```
Posed capture (recommended):  import -> train -> align --check -> web
  photos + LiDAR depth + ARKit poses + mesh, from one scan (3d Scanner App "All Data", or a transforms.json)

LiDAR mesh only:              mesh -> web                    (measuring, no splat)

Mesh + video:                 mesh -> frames -> colmap -> train -> align --auto -> web
  a LiDAR mesh plus a separate walkthrough video; COLMAP solves the video's poses
```

**World frame** (used by everything, including measurements): Y-up, right-handed, metres. The ground floor sits at
`y = 0` and the footprint is centred on the origin. Walls are rotated onto the X/Z axes, with the long side along X.
The LiDAR mesh defines this frame. Posed captures are registered to it at import; a splat from the video route gets a
similarity transform (scale + rotation + translation) into it.

The package also holds the app itself (`spectra_capture.app`: the window, the local server, projects and jobs); see
the [main README](../README.md).

## Setup (Windows)

The root `setup.ps1` does everything below except training. Details:

### 1. Capture tools (Python + Node)

```powershell
cd capture
.\scripts\setup.ps1
.\.venv\Scripts\Activate.ps1
spectra-capture --version
```

This creates `capture/.venv` (numpy, scipy, trimesh, Pillow) and installs two pinned Node CLIs into `capture/node_modules`:

- `gltfpack` 1.3 for mesh simplification and meshopt compression
- `@playcanvas/splat-transform` 3.12 for splat decimation and `.spz` encoding

Requirements: Python 3.11+, Node 20+, and **ffmpeg** on PATH (`winget install Gyan.FFmpeg`).

### 2. COLMAP (camera poses)

1. Download `colmap-x64-windows-cuda.zip` from <https://github.com/colmap/colmap/releases> and unzip it, e.g. to `C:\Tools\COLMAP`.
2. Point Spectra at it, either by adding that folder to PATH or by setting:
   ```powershell
   setx SPECTRA_COLMAP "C:\Tools\COLMAP\COLMAP.bat"
   ```
3. Optional: [GLOMAP](https://github.com/colmap/glomap/releases) is a much faster global mapper for large captures (`--mapper glomap`).

If GPU SIFT fails on the RTX 5060 (older COLMAP builds weren't compiled for Blackwell), add `--no-gpu`. It's slower but works the same.

### 3. Training environment (PyTorch + gsplat)

The RTX 5060 is a Blackwell GPU (sm_120). It needs a PyTorch build for CUDA 12.8 or newer, and gsplat compiles its CUDA kernels on first use.

```powershell
winget install --id=astral-sh.uv -e        # fetches Python 3.12 for the training venv
.\scripts\setup-train.ps1 -CheckOnly        # reports anything missing
.\scripts\setup-train.ps1                   # ~3 GB download + 10-20 min kernel compile
```

What the script checks first:

| Requirement | On the reference laptop (2026-11-30) |
|---|---|
| CUDA toolkit (nvcc) | 13.5, so the script picks the `cu130` PyTorch wheels |
| MSVC C++ build tools | VS 2022 Build Tools |
| git | installed |
| `uv` | installed into `capture/.venv` with `pip install uv` (no installer needed); `winget install astral-sh.uv` also works |
| RTX 5060 powered on | The G14's *Eco* GPU mode cuts power to the dGPU: switch to *Standard* or *Ultimate* in Armoury Crate / G-Helper and keep the charger plugged in while training. `-WithoutGpu` installs anyway and skips the GPU test |

The script creates `capture/.venv-train` (with its own Python in `capture/.python`), clones gsplat at tag `v1.5.3` into `capture/third_party/gsplat`, and compiles gsplat's CUDA kernels into `capture/.torch-extensions` (about 3 minutes), where `train` finds them. It installs the example trainer's requirements inside the VS x64 build environment, then runs `scripts/gsplat_smoke.py` to build the kernels and render a test frame. Flags you may need:

- `-Cuda cu128`: use PyTorch's CUDA 12.8 wheels. You also need the CUDA 12.8 toolkit on PATH, because the toolkit's major version must match the wheels'.
- `-GsplatRef main`: newer gsplat. Try this if the v1.5.3 kernels don't compile with CUDA 13.
- `-Torch` / `-TorchVision`: pin other versions.

> **Alternative:** WSL2 with Ubuntu usually installs PyTorch and gsplat with fewer surprises. Run `wsl --install`, install the CUDA toolkit for WSL, then `pip install torch gsplat`. Point `spectra-capture train --python` at that interpreter, or run the trainer there directly. The rest of the pipeline stays on Windows.

**Windows fixes the script (and `train`) apply.** gsplat v1.5.3 and its tools were written for Linux first. On
Windows with CUDA 13 they need:

| Problem | Fix |
|---|---|
| CUDA 13's headers refuse MSVC's traditional preprocessor (`fatal error C1189`) | `CL=/Zc:preprocessor` for every build |
| gsplat's JIT build passes GCC flags to MSVC (`D8021 /Wno-attributes`) | patch `_backend.py` to use `/O2` on Windows, as its `setup.py` already does |
| Two kernel instantiations differ from the header only in top-level `const`, which MSVC mangles (`LNK2019`, 38 symbols) | drop the `const` in the instantiations |
| PyTorch can't find `ninja` | put the training venv's `Scripts` on PATH |
| gsplat's pycolmap reads 8-byte counts as 4-byte on Windows | patch `scene_manager.py` (`PYCOLMAP_FIXES` in `train.py`) |

All of them are idempotent and listed in `src/spectra_capture/train.py`.


## Try it first with the demo house

The demo needs no scan or GPU. It's a synthetic two-storey house: the LiDAR-style mesh is Z-up, in centimetres and rotated, and the splat sits in a random structure-from-motion frame. Running it exercises everything except COLMAP and training:

```powershell
spectra-capture demo  --scene demo
spectra-capture mesh  --scene demo --input raw/lidar_demo.ply
spectra-capture align --scene demo --auto
spectra-capture web   --scene demo
spectra-capture status --scene demo
```

`--scene demo` resolves to `<repo>/scenes/demo`. Any value containing a path separator is used as a folder path instead.

## Posed capture (recommended)

```powershell
spectra-capture import --scene C:\Scans\living-room --input 4e640da2e3.zip           # Stray Scanner: no mesh needed
spectra-capture import --scene C:\Scans\living-room --input "Living room.zip" [--mesh "Living room.obj"]
spectra-capture train  --scene C:\Scans\living-room --preset quick      # needs .venv-train (setup-train.ps1)
spectra-capture align  --scene C:\Scans\living-room --check --no-icp
spectra-capture web    --scene C:\Scans\living-room
```

`import` copies (or unzips) the export into `raw/capture/`, so the project doesn't depend on the phone export staying
where it was. Then it:

1. **Reads the frames.**
   - Stray Scanner (`stray.py`): `rgb.mp4`, `depth/NNNNNN.png` (16-bit millimetres), `confidence/NNNNNN.png` and
     `odometry.csv` (position, quaternion and intrinsics per frame). The video is decoded with PyAV. A frame is
     kept each time the phone has moved 3 cm or turned 3 degrees, the sharpest of the frames in between, and saved
     at 1600 px.
   - 3d Scanner App: `frame_NNNNN.jpg` + `frame_NNNNN.json` (`cameraPoseARFrame`, `intrinsics`),
     `depth_NNNNN.png` (16-bit millimetres) and `conf_NNNNN.png`.
   - nerfstudio: `transforms.json` with `fl_x/fl_y/cx/cy`, a `transform_matrix` per frame and an optional
     `depth_file_path`.
2. **Checks the conventions against the data.** Row- vs column-major comes from where the (0, 0, 0, 1) row sits.
   OpenGL vs OpenCV camera axes come from projecting each photo's LiDAR depth into a neighbouring photo: only the
   right convention makes them agree. The median disagreement is logged ("photos agree on depth to 0.5 cm").
3. **Gets the mesh.** It uses the mesh given, or one inside the export. Otherwise (Stray Scanner never has one) it
   builds the mesh from the depth maps (`fusion.py`):
   - Every frame's high-confidence depth goes into a truncated signed distance field on 1.5 cm voxels, so each
     voxel averages hundreds of readings.
   - Surface nets then extract the surface: smooth, evenly sized triangles that plane fitting works well on.
   - The result is `raw/lidar-fused.ply`, in the photos' own frame.

   Before fusing, the phone's tracking drift is corrected (`drift.py`):
   - Each keyframe's LiDAR points are matched, point-to-plane, to surfaces seen at least 2 seconds earlier.
   - One sparse least-squares problem gives a smooth shift, and a turn about the vertical, per keyframe. Tilt isn't
     corrected: ARKit keeps gravity, so it doesn't drift. Each match constrains only along its surface normal, and
     neighbouring keyframes are tied together.
   - Only the mesh uses the corrections. The photos keep the phone's poses for training.
     - They're what the photos agree with.
     - Part of the depth disagreement is the LiDAR's own distance error, not drift.
     - On a real scan, training on depth-corrected poses fell apart more often.
   - `--keep-poses` skips this.

   Either way the mesh is then brought into the world frame, as `mesh` does.
4. **Picks frames**: sharp ones that each add a viewpoint (at least 4 cm or 4 degrees from the last), at most 600.
5. **Builds a LiDAR point cloud** (high-confidence depth, 1.5 cm voxels, coloured from the photos) to start the splat.
6. **Registers the photos to the mesh.** The mesh normally shares ARKit's frame, so a rigid ICP and then a
   point-to-plane refinement are enough. If not, it falls back to the automatic search used for video captures.
7. **Writes a COLMAP dataset** in `posed/` (`images/`, `sparse/0/{cameras,images,points3D}.bin`, pinhole cameras),
   already in the world frame.

`train` then uses `posed/` with `--no-normalize-world-space`, so the splat comes out in metres and in place: no
alignment search, no scale estimate. `align --check --no-icp` only records how well it fits.

To try it without a phone, `spectra-capture demo-capture --scene x --output export` writes a synthetic export of the
demo house (photos, depth, poses and `export.obj`) that `import` reads like a real one.

## Capturing for the other routes

### LiDAR scan (mesh)

- Any LiDAR app's mesh export works (Polycam, Scaniverse, 3d Scanner App). **GLB** is easiest (glTF is Y-up and in metres, so nothing has to be guessed). OBJ and PLY also work: `mesh` detects the up axis and units, and `--up` / `--units` override it.
- Scan **all floors in one session** if you can, so they share a frame. Separate scans per floor would need aligning to each other first (see *What's next*).
- Turn the lights on, move slowly, and include the floor and ceiling edges. The floor and ceiling heights are detected from the mesh and drive the section box's "cut above this floor".
- Textures aren't needed: measuring uses the geometry, and the splat supplies the photoreal look.

### Video walkthrough (splat)

- **Turn HDR video off** (iPhone: Settings → Camera → Record Video → HDR Video). HDR frames come out washed out after conversion.
- Use 4K or 1080p at 30 fps, and **lock exposure and focus** (long-press AE/AF Lock). Varying exposure turns into colour blotches in the splat.
- Walk slowly, about one step per second. Sweep each room at two heights (chest and knee), facing the walls, and go slowly through doorways. Doorways are where COLMAP breaks a scene apart.
- Avoid filming yourself in mirrors and keep moving objects (people, pets) out of shot.
- Use one clip per floor, or one continuous clip. All clips should come from the same camera and resolution. Portrait clips are rotated automatically to match the first clip.
- Expect about 2 kept frames per second of video. 300-900 frames is the sweet spot for a house.

## Workflow

```powershell
# 1. LiDAR mesh -> world frame (+ floor detection)
spectra-capture mesh   --scene home --input raw/polycam.glb

# 2. video -> sharp frames (raw/ is just a convention; any path works)
spectra-capture frames --scene home --video raw/ground.mp4 --video raw/upstairs.mp4

# 3. camera poses (exhaustive matching up to 300 frames, sequential above that)
spectra-capture colmap --scene home

# 4. train on the GPU (start with --preset quick to check coverage in ~10-15 min)
spectra-capture train  --scene home --preset quick
spectra-capture train  --scene home                  # 8gb preset, roughly an hour (estimate)

# 5. splat -> world frame
spectra-capture align  --scene home --auto

# 6. web assets + manifest
spectra-capture web    --scene home --name "Home"
```

Each step writes into a fixed layout under `scenes/home/` (see `src/spectra_capture/paths.py`). That means you can re-run a single step, or swap in your own splat: `align --splat` / `web --splat` accept any standard 3DGS PLY, e.g. from Postshot, Polycam or Luma.

### Training presets (8 GB VRAM)

gsplat runs its **MCMC** strategy, which keeps a hard cap on the number of Gaussians. Memory therefore stays flat instead of spiking during densification. Frames are already ≤ 1600 px, and rasterization uses `--packed` mode.

| Preset | Max Gaussians | SH degree | Steps | Use |
|---|---|---|---|---|
| `quick` | 400k | 1 | 7,000 | preview poses and coverage |
| `8gb` (default) | 1.2M | 3 | 30,000 | final quality |
| `6gb` | 700k | 2 | 30,000 | if `8gb` runs out of memory |

If you run out of memory: close other GPU apps, use `--preset 6gb` or `--cap-max 900000`, or re-extract frames with `--max-size 1280`. `--viewer` keeps gsplat's live viewer at <http://localhost:8080>. Anything after `--` goes straight to the trainer, e.g. `train -- --antialiased`.

### Alignment

**Auto** (`align --auto`) finds the dominant wall and floor directions in both captures. It tries all 24 ways to match those axes, estimates scale from the robust bounding boxes, and keeps the candidate that ICP fits best. On the synthetic house it recovers the true transform to within 0.01° and 0.1%. Real captures should look at the verdict:

- **good**: at least 60% of splat points lie within 5 cm of the mesh
- **check**: 35-60%; open `align/preview.ply` (grey = mesh, coloured = splat) in CloudCompare or MeshLab
- **poor**: use point pairs instead

**Point pairs** are the reliable fallback, and they are needed for symmetric rooms:

1. Run `spectra-capture align --scene home --export-picking`. It writes `align/picking/splat_points.ply` (splat frame, coloured) and a template.
2. In CloudCompare, open that file and `world/mesh_world.ply`. Use **Tools → Point picking** to read the coordinates of the same physical points in both: door frame corners, window sill ends, the corner of a counter. Pick at least 3 (4-6 is better), spread across the house.
3. Save the pairs as `align/points.json` (copy `picking/points.template.json`), then run `spectra-capture align --scene home`. ICP refines the manual fit, and the manual fit is kept if ICP makes things worse.

`align --check` is for a splat and mesh that came from the same app and are already in one frame. It reports the fit and refines it with ICP.

The transform maps splat to world and is saved as `align/transform.json`, with both a 4×4 `matrix` and the separate scale/rotation/translation. `web` bakes it into the splat. Positions, orientations and scales are transformed, and the spherical-harmonic colour coefficients are rotated too, so reflections stay on the right surfaces.

## Outputs (`scenes/<name>/web/`)

| File | What | Typical size |
|---|---|---|
| `scene.json` | manifest the viewer loads (below) | 2 KB |
| `mesh.glb` | render mesh, ≤ 250k tris, `EXT_meshopt_compression`, float positions | ~1 MB |
| `collision.glb` | walk-mode collision, ≤ 40k tris, plain glTF | ~0.7 MB |
| `splat_high.spz` | desktop tier: ≤ 1M splats, SH degree 1 | ~13 MB |
| `splat_low.spz` | phone tier: ≤ 300k splats, SH degree 0 | ~3.6 MB |

These sizes are scaled from the test runs (120k tris → 0.48 MB; 404k SH-1 splats → 5.3 MB). Real scans will vary.

The `.spz` files are encoded by splat-transform as SPZ v3 (gzip, about 13 bytes per splat at SH 1). A test decodes them and checks that positions match the world-frame PLY, so no axis gets flipped silently. Use `web --keep-build` to keep `web/_build/splat_world.ply` (the cleaned, full-SH, world-frame splat) for inspection in [SuperSplat](https://superspl.at/editor).

Cleanup before encoding removes:

- NaN, near-transparent and huge splats
- anything more than 0.75 m outside the house bounds, which catches the garden seen through windows
- statistically isolated floaters

When a tier is over budget it's reduced with splat-transform's adaptive decimation, which merges splats by local error rather than just dropping them.

```jsonc
{
  "spectra": 1,
  "name": "Home",
  "frame": { "up": "+y", "units": "meters", "handedness": "right", "origin": "ground floor at y=0, footprint centred on x/z" },
  "bounds": { "min": [-6.0, 0.0, -4.0], "max": [6.0, 5.6, 4.0] },
  "floors": [ { "id": 0, "name": "Ground floor", "elevation": 0.0, "ceiling": 2.7, "area": 96.0 },
              { "id": 1, "name": "Floor 1", "elevation": 3.0, "ceiling": 5.6, "area": 93.4 } ],
  "assets": {
    "measure":   { "url": "../world/mesh_world.glb", "triangles": 1200000, "bytes": 0 },  // full resolution, for measuring
    "mesh":      { "url": "mesh.glb", "triangles": 250000, "bytes": 0, "compression": "EXT_meshopt_compression" },
    "collision": { "url": "collision.glb", "triangles": 40000, "bytes": 0 },
    "splats": [ { "id": "high", "url": "splat_high.spz", "count": 1000000, "shDegree": 1, "bytes": 0, "format": "spz-v3" },
                { "id": "low",  "url": "splat_low.spz",  "count": 300000,  "shDegree": 0, "bytes": 0, "format": "spz-v3" } ]
  },
  "alignment": { "method": "auto+icp", "fitness": 0.87, "rmse_m": 0.029, "coverage": 0.99, "verdict": "good" }
}
```

Floor names you edit in `scene.json` are kept when `web` is re-run. `measure` points at the full-resolution world mesh: the workspace measures on it, never on the simplified `mesh.glb`.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `colmap` registers < 80% of frames, or splits into several models | Walk slower through doorways, add frames (`frames --fps 8`), try `--matcher exhaustive`, or use `--vocab-tree` with sequential matching for loop closure |
| COLMAP crashes on feature extraction | `colmap --no-gpu` |
| Trainer fails to start, CUDA not available | Is the GPU in Eco mode? Check with `.\scripts\setup-train.ps1 -CheckOnly` |
| gsplat kernel compile errors | Run `setup-train.ps1` again (it loads the VS build environment). If it still fails, try `-GsplatRef main` or `-Cuda cu128` |
| CUDA out of memory | `--preset 6gb`, `--cap-max 900000`, or `frames --max-size 1280` |
| `mesh` reports an odd ceiling height | Units or up axis guessed wrong: pass `--units m` / `--up +y` |
| Auto alignment verdict *poor* | Use point pairs (see Alignment) |

## The installed app

`packaging\build.ps1` freezes this package with PyInstaller. `Spectra.exe` runs `spectra_capture.app`, and
`spectra-capture.exe` is this command line: the app runs every processing step with it. `runtime.py` says where things
are in each layout:

| | Source checkout | Installed app |
|---|---|---|
| Viewer | `viewer\dist` | `current\_internal\viewer` |
| Node tools | `capture\node_modules`, Node.js on PATH | `current\_internal\node` (node.exe included) |
| Training environment | `capture\` | `%LOCALAPPDATA%\SpectraTraining`, or the folder set in Preferences |

`SPECTRA_TRAINING_HOME` overrides the training folder; the app sets it for its steps from Preferences.
`spectra-capture patch-gsplat <gsplat folder>` applies the Windows build fixes; `setup-train.ps1` calls it.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The 58 tests cover:

- training: the whole retry loop with a stand-in trainer (out of GPU memory on full-size photos, then half size),
  stopping when most Gaussians fade out
- drift correction: a synthetic scan with drift injected (6 cm and 1 degree by the end) gets its cameras back to
  within 1.5 cm (median)
- Stray Scanner import from a synthetic export (video, depth, odometry): the mesh built from depth lies within a few mm
  of the true room, cameras land within 5 mm; old and new `odometry.csv` layouts; surface nets on an exact sphere
  (sub-millimetre, watertight, normals outward)
- posed import against ground truth: camera positions to 2 mm, registration under 3 mm rms, both matrix layouts,
  zip exports, re-runs, wrong-axis detection, a missing mesh, and zip entries that try to escape the project
- the COLMAP model gsplat reads, the Windows build fixes (pycolmap, gsplat flags and instantiations, CL), and training on phone poses in metres
- the app server: token, cookie and Host checks, which project files may be served, measurement validation,
  background jobs, writing only to paths chosen in a save dialog, moving projects to the trash
- updates, against a stand-in for Velopack: check, download, restart to update (never while processing runs),
  install on close, automatic checks following the preference, a source checkout that only reports; the installed
  app's file layout; the training-folder preference
- SH rotation (exact to 1e-9 for degrees 1-3), covariance transforms and quaternion maths
- gsplat-compatible PLY layout, unit and up-axis detection, floor detection
- auto and point-pair alignment against ground truth
- frame extraction with mixed portrait/landscape clips
- the full web build, including decoding the `.spz` output

## Not verified yet

- **Real exports.** The posed importer follows the documented 3d Scanner App and nerfstudio layouts and was tested on
  synthetic exports. Training on them works (RTX 5060, CUDA 13.5): a 3,000-step quick run took about 3 minutes and
  the splat landed on the mesh with an identity transform. COLMAP (video route only) hasn't run here.
- **The pycolmap fix.** gsplat's trainer reads COLMAP models with a pycolmap fork that unpacks 8-byte counts with
  `struct` "L", which is 4 bytes on Windows, so it can't read any binary model there. `train` patches the training
  venv's copy before each run (see `PYCOLMAP_FIXES` in `train.py`).
- **Alignment thresholds** for the video route were tuned on synthetic data; real splats are noisier.
