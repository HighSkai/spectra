# Design decisions

The main library and design choices, and what they were weighed against.

## 0.4: local scan-and-measure app

| Area | Choice | Why (alternatives considered) |
|---|---|---|
| Application shell | **pywebview** (Edge WebView2) around a local Python server | One install with the Python pipeline, native window and file dialogs, a few MB (vs Electron: ~150 MB and still needs Python for processing; vs a browser tab: doesn't feel like an application) |
| Capture | **One posed capture**: photos + LiDAR depth + ARKit poses | The splat trains on the phone's metric poses in the mesh's frame: no COLMAP, no scale guess, fewer failures on plain walls (vs a LiDAR mesh plus a separate video, which is kept as a second route) |
| Processing in the app | **Each step is a `spectra-capture` subprocess** | The app and the command line can't drift apart; cancel kills one process tree; progress comes from the tools' own output |
| Local server | **Standard-library HTTP server** on 127.0.0.1 | Few endpoints, no extra dependency (vs FastAPI, used in 0.3) |
| Local security | **Per-launch token** → HttpOnly SameSite cookie, Host check, writes only to save-dialog paths | Stops other web pages and DNS rebinding from reaching the projects through localhost |
| Measuring surface | **The full-resolution LiDAR mesh**, BVH-picked | The mesh is metric and sharp; splats are fuzzy at edges. The simplified display mesh is never measured on |
| Snapping | **Plane fitting** (fitted surface, edge = 2 planes, corner = 3 planes) | Averages out LiDAR noise and recovers the corners LiDAR meshes round off (vs vertex snapping, which on a scan only snaps to noise; kept as an option for clean meshes) |
| Accuracy | **Per-measurement ± estimate + scale calibration** | Honest about what the scan can do; calibration against a tape removes the biggest term, the scan's overall scale |
| View cube | **CSS 3D cube** synced to the camera | Full control of the look, no dependence on the controls implementation (vs drei's gizmo, which expects OrbitControls) |
| Labels | **One screen-space layer with decluttering** | Readable where measurements cluster (vs one floating HTML element per label) |
| Look | **Image-editor / CAD workspace**: neutral greys, blue for selection, Segoe UI | What the tool is: a precise desktop application, not a website |

## Kept from earlier versions

| Area | Choice | Why |
|---|---|---|
| Splat renderer | **Spark** (`@sparkjsdev/spark` 2.4) | Maintained, sorts splats with meshes, and its per-splat shader graph does the section-box clipping |
| Splat training | **gsplat** (MCMC strategy) | Works with current PyTorch on Blackwell, hard Gaussian cap for 8 GB GPUs (vs Nerfstudio, which pins older torch/CUDA) |
| Mesh compression | **gltfpack** | Best simplifier + `EXT_meshopt_compression`, decoded natively by three.js |
| Splat encoding | **splat-transform → SPZ** | About 10x smaller than PLY, loaded natively by Spark; adaptive decimation |
| Walk collision | **three-mesh-bvh** | Capsule vs. scan triangles, exact and small (vs a full physics engine); the same BVH does picking |
| State | **zustand** | The standard pairing for react-three-fiber |

## World frame

Everything uses the frame produced from the LiDAR mesh: **Y-up, right-handed, metres, ground floor at y = 0, walls
aligned to X/Z**. Measurements are stored in it, so a re-processed project keeps its measurements as long as the mesh
doesn't change.

## Visual language

- Workspace greys from `#161616` (inputs) to `#3c3c3c` (hover), with hairline separators.
- `#1473e6` for selection, primary buttons and focus; `#31a8ff` for measurements in the scene.
- Snap cursor colours: magenta for edges and corners, cyan for fitted surfaces, red/green/blue for X/Y/Z axis locks.
- Segoe UI for the interface, JetBrains Mono for numbers in the log.
- The logo ([assets/logo.svg](assets/logo.svg)) is a house outline in blue with a white dimension line across it.
