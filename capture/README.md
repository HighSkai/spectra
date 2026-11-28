# Spectra Phase 1: capture pipeline

This pipeline turns a **LiDAR phone scan** and a **video walkthrough** of the house into web-ready assets that share one coordinate frame:

```
LiDAR export (.glb/.obj/.ply) ──► mesh ──► world/mesh_world.glb ─────────────┐
                                                                             ├─► align ──► web ──► web/scene.json
video(s) ──► frames ──► colmap ──► train (gsplat, RTX 5060) ──► splat.ply ───┘                    mesh.glb, collision.glb
                                                                                                  splat_high.spz, splat_low.spz
```

**World frame** (used by every later phase, including device positions): Y-up, right-handed, meters. The ground floor sits at `y = 0` and the footprint is centred on the origin. Walls are rotated onto the X/Z axes, with the long side of the house along X. The LiDAR mesh defines this frame, and the splat gets a similarity transform (scale + rotation + translation) into it.

## Setup (Windows, run on the G14)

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

| Requirement | Status on this machine (2026-11-26) |
|---|---|
| CUDA toolkit (nvcc) | 13.5 installed, so the script picks the `cu130` PyTorch wheels |
| MSVC C++ build tools | VS 2022 Build Tools installed |
| git | installed |
| `uv` | **missing**: install it with the winget line above |
| RTX 5060 powered on | **off**: Windows lists it with status *Unknown*. The G14's *Eco* GPU mode cuts power to the dGPU. Switch to *Standard* or *Ultimate* in Armoury Crate / G-Helper, and keep the charger plugged in while training. |

The script creates `capture/.venv-train` and clones gsplat at tag `v1.5.3` into `capture/third_party/gsplat`. It installs the example trainer's requirements inside the VS x64 build environment, then runs `scripts/gsplat_smoke.py` to build the kernels and render a test frame. Flags you may need:

- `-Cuda cu128`: use PyTorch's CUDA 12.8 wheels. You also need the CUDA 12.8 toolkit on PATH, because the toolkit's major version must match the wheels'.
- `-GsplatRef main`: newer gsplat. Try this if the v1.5.3 kernels don't compile with CUDA 13.
- `-Torch` / `-TorchVision`: pin other versions.

> **Alternative:** WSL2 with Ubuntu usually installs PyTorch and gsplat with fewer surprises. Run `wsl --install`, install the CUDA toolkit for WSL, then `pip install torch gsplat`. Point `spectra-capture train --python` at that interpreter, or run the trainer there directly. The rest of the pipeline stays on Windows.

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

## Capturing your house

### LiDAR scan (mesh)

- Use Polycam (LiDAR mode) or Scaniverse on a LiDAR iPhone or iPad. **Export GLB** (glTF is Y-up and in meters, so nothing has to be guessed). OBJ and PLY also work: `mesh` detects the up axis and units, and `--up` / `--units` override it.
- Scan **all floors in one session** if you can, so they share a frame. Separate scans per floor would need aligning to each other first (see *What's next*).
- Turn the lights on, move slowly, and include the floor and ceiling edges. The floor and ceiling heights are detected from the mesh and drive the viewer's floor selector and dollhouse cutaway.
- Textures aren't needed. Mesh mode is the blueprint look, and the splat supplies the photo-real look.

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
  "rooms": [],                       // filled in Phase 2 (room editor); preserved across re-runs
  "assets": {
    "mesh":      { "url": "mesh.glb", "triangles": 250000, "bytes": 0, "compression": "EXT_meshopt_compression" },
    "collision": { "url": "collision.glb", "triangles": 40000, "bytes": 0 },
    "splats": [ { "id": "high", "url": "splat_high.spz", "count": 1000000, "shDegree": 1, "bytes": 0, "format": "spz-v3" },
                { "id": "low",  "url": "splat_low.spz",  "count": 300000,  "shDegree": 0, "bytes": 0, "format": "spz-v3" } ]
  },
  "alignment": { "method": "auto+icp", "fitness": 0.87, "rmse_m": 0.029, "coverage": 0.99, "verdict": "good" }
}
```

Floor names and rooms you edit in `scene.json` are kept when `web` is re-run.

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

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The 23 tests cover:

- SH rotation (exact to 1e-9 for degrees 1-3)
- covariance transforms and quaternion maths
- gsplat-compatible PLY layout
- unit and up-axis detection, and floor detection
- auto and point-pair alignment against ground truth
- frame extraction with mixed portrait/landscape clips
- the full web build, including decoding the `.spz` output
- the COLMAP and trainer command lines

## Not verified yet

- **COLMAP and gsplat training haven't run on real data.** COLMAP isn't installed on this machine yet, and the dGPU is switched off. The command lines were checked against gsplat's own benchmark scripts and source, and the trainer wrapper drops any flag the installed gsplat version doesn't recognise. The first real run is still the actual test.
- **The alignment thresholds were tuned on synthetic data.** Real splats are noisier than the demo, so expect a lower fitness percentage for the same visual quality.

## What's next

- Phase 2 (the viewer) is built: see [`../viewer/README.md`](../viewer/README.md). Running the demo house in Spark confirmed that the aligned, SH-rotated `.spz` sits exactly on the mesh.
- Phase 3 (devices + backend) is built: see [`../backend/README.md`](../backend/README.md). It reads rooms and floors from the same `scene.json`, so draw your rooms before placing ESPresense nodes.
- Demo rooms come from `scripts/demo_rooms.py`. For real scenes, draw rooms with the viewer's room editor.
- Capture follow-ups:
  - per-floor scan merging (align scan B to scan A with the same ICP)
  - precomputed feature edges for very dense scans
  - Spark `.rad` LoD streaming for very large splats
