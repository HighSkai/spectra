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

## 0.5: installer and updates

| Area | Choice | Why (alternatives considered) |
|---|---|---|
| Freezing | **PyInstaller**, one folder, two programs from one entry point | `Spectra.exe` (no console) and `spectra-capture.exe` (the steps) share one copy of Python and the libraries. It has mature hooks for numpy, scipy and pywebview, and starts faster than one-file mode (vs Nuitka: long compiles, little gain for an app that spends its time in numpy and the GPU) |
| Installer and updates | **Velopack** | Per-user install with no administrator prompt; delta packages (a 1 MB update instead of 160 MB); applies an update after the app exits and can restart it; has a Python binding and a GitHub release source (vs Inno Setup: a full installer for every update and a custom updater; vs a home-made updater: more code to get right, no uninstall entry) |
| Update source | **GitHub releases** of the public repository | No server to run; `vpk upload github` publishes the feed (`releases.win.json`) with the installer |
| Node tools in the app | **Bundled node.exe** with a pruned `node_modules` (Windows x64 only, no source maps) | gltfpack and splat-transform keep working exactly as in a source checkout (vs porting SPZ writing and mesh simplification to Python) |
| Training environment | **Outside the install folder** (`%LOCALAPPDATA%\SpectraTraining`) | Updates replace the install folder and a reinstall wipes it; PyTorch, gsplat and the compiled kernels take several GB and minutes to rebuild |

## 0.5.1: Stray Scanner

| Area | Choice | Why (alternatives considered) |
|---|---|---|
| Recommended capture app | **Stray Scanner** | Free and open source, and it saves exactly what the splat needs: video, LiDAR depth with confidence, and ARKit poses and intrinsics per frame (vs 3d Scanner App, whose exports are now partly behind a subscription) |
| Video decoding | **PyAV** | FFmpeg's decoders inside Python, LGPL, about 40 MB. It decodes a minute of 1920 x 1440 HEVC in about 6 s (vs OpenCV: much larger for one feature; vs a system ffmpeg.exe: one more thing to install or ship) |
| Drift correction | **Shift + heading turn per keyframe, one sparse least-squares solve** (scipy) over point-to-plane matches to surfaces seen 2+ s earlier, **for the mesh only** | Tilt isn't corrected (ARKit keeps gravity; freeing it fit depth noise with 2 degrees of invented tilt). The photos keep ARKit's poses: they agree with them, and training on depth-corrected poses made one real scan's splat collapse more often. Solving all keyframes together can't cascade: an earlier version that aligned frame by frame carried each error forward and made 4 cm of drift into 17 cm. Point-to-plane rows constrain only what a surface pins down. No SLAM library needed (vs a full bundle adjustment or a SLAM package: heavy for what ARKit's own tracking already gets mostly right) |
| Mesh from depth | **Own TSDF fusion + surface nets** in numpy | No library needed. An exact SDF sphere comes out to 0.2 mm at 2 cm voxels, and a synthetic room to a few mm (vs Open3D: no build for Python 3.15 and several hundred MB; vs marching cubes from scikit-image: a dependency for one function, with thinner triangles) |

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
