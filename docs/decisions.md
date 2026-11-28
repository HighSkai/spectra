# Design decisions

The main library and integration choices, and what they were weighed against.

| Area | Choice | Why (alternatives considered) |
|---|---|---|
| Splat renderer | **Spark** (`@sparkjsdev/spark` 2.4, three ≥ 0.180) | Maintained. Sorts splats together with normal meshes, and has a per-splat shader graph for the scan-line transition (vs GaussianSplats3D, whose development has slowed, and drei `<Splat>`, which is too basic) |
| Splat training | **gsplat** (MCMC strategy) | Thin, works with current PyTorch on Blackwell, hard Gaussian cap for 8 GB (vs Nerfstudio, which pins older torch/CUDA) |
| Backend | **Python FastAPI** | Same language as the pipeline; zeroconf, aiomqtt and numpy are ready to use (vs Rust Axum: leaner, but slower to build) |
| Database | **SQLite** (WAL), plain SQL | One file, no extra container, easily handles one home's write rate (vs Postgres) |
| BLE nodes | **ESPresense** firmware | Flashed from a web page; passive scanning by default; already groups adverts into fingerprints (vs custom PlatformIO firmware) |
| Device blocking | **Sinkhole protocol + `client-block`/`client-unblock`** | Sinkhole has no per-device block yet, so Spectra adds two commands to its protocol ([sinkhole-protocol.md](sinkhole-protocol.md)) (vs Pi-hole or AdGuard APIs) |
| NetPulse | **CSV export + webhook** | Uses what NetPulse already has; NetPulse itself doesn't change (vs adding a JSON API to NetPulse) |
| DHCP on a consumer router | **Listen to DHCP broadcasts** | The router has no lease API; traffic becomes DNS queries per minute from Sinkhole, or multicast chatter |
| Smaller pieces | aiomqtt, python-zeroconf, a built-in SSDP listener, hand-drawn SVG charts | Small and maintained; the charts follow Sinkhole and NetPulse, which draw their own |
| Mesh compression | **gltfpack** (meshoptimizer) | Best simplifier + `EXT_meshopt_compression`, which three.js decodes natively |
| Splat encoding | **splat-transform → SPZ** | Writes SPZ (~10× smaller than PLY), which Spark loads natively; adaptive decimation |
| Walk collision | **three-mesh-bvh** | Capsule vs. scan triangles: tiny and exact (vs Rapier: full physics, ~1-2 MB WASM) |
| Glow | **pmndrs postprocessing** | Bloom in one merged pass, turned off at Low quality (vs UnrealBloomPass, or shader-only fake glow) |
| UI styling | **Plain CSS + design tokens** | Small, highly custom UI (vs Tailwind) |
| State | **zustand** | The standard pairing for react-three-fiber |

## Shared world frame

Every phase uses the frame produced by `spectra-capture mesh`: **Y-up, right-handed, metres, ground floor at y = 0,
walls aligned to X/Z**. Device pins, ESPresense node positions, device tracks and room polygons are all stored in this
frame. Re-scanning the house therefore means re-aligning the new scan to the old one, so existing positions stay valid.

## Visual language

- Near-black navy background (`#0A0D12`) with one cyan accent (`#38E8FF`) for the UI and Wi-Fi devices.
- Violet (`#A98BFF`) is reserved for Bluetooth devices.
- Space Grotesk for display text, JetBrains Mono for numbers and labels.
- The logo ([assets/logo.svg](assets/logo.svg)) is the house outline in the cyan-to-violet gradient, with a Wi-Fi orb
  and its signal rings, and a Bluetooth dot.
