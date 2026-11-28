<p align="center">
  <img src="docs/assets/banner.png" alt="Spectra: a live 3D twin of your home, with every Wi-Fi and Bluetooth device in its room" width="100%">
</p>

<p align="center">
  <img alt="Release" src="https://img.shields.io/badge/release-v0.3.0-38e8ff?style=flat-square&labelColor=0a0d12">
  <img alt="Python" src="https://img.shields.io/badge/python-3.12%2B-38e8ff?style=flat-square&logo=python&logoColor=white&labelColor=0a0d12">
  <img alt="TypeScript" src="https://img.shields.io/badge/typescript-react%20%2B%20three.js-38e8ff?style=flat-square&logo=typescript&logoColor=white&labelColor=0a0d12">
  <img alt="FastAPI" src="https://img.shields.io/badge/backend-FastAPI-a98bff?style=flat-square&logo=fastapi&logoColor=white&labelColor=0a0d12">
  <img alt="Docker" src="https://img.shields.io/badge/deploy-docker%20compose-a98bff?style=flat-square&logo=docker&logoColor=white&labelColor=0a0d12">
  <img alt="Tests" src="https://img.shields.io/badge/tests-77%20passing-3fb950?style=flat-square&labelColor=0a0d12">
  <img alt="Network" src="https://img.shields.io/badge/network-LAN%20only-8b949e?style=flat-square&labelColor=0a0d12">
</p>

<p align="center">
  <b>Walk through a 3D scan of your home and see every Wi-Fi and Bluetooth device in the room where it is, live.</b>
</p>

<p align="center">
  <a href="#about">About</a> ·
  <a href="#features">Features</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#privacy-and-security">Privacy</a> ·
  <a href="#roadmap">Roadmap</a>
</p>

<p align="center">
  <img src="docs/assets/screenshots/overview.png" alt="Orbit view of the demo house with live Wi-Fi (cyan) and Bluetooth (violet) device markers" width="100%">
</p>

## About

Spectra is a self-hosted digital twin of a home. A LiDAR scan and a short video walkthrough become a 3D model you can
orbit or walk through in the browser, on a laptop or a phone. On top of it, Spectra draws the devices on your network as
they come and go:

- **Wi-Fi devices** are discovered passively on the local network.
- **Bluetooth devices** are heard by a few ESP32 nodes and placed in 3D by trilateration.

Each device is a glowing orb. Its ring shows the signal and its pulse shows how busy it is. Click one for its signal
history, drag it to pin it in place, or scrub back through the last 24 hours to see where things were.

It runs on one always-on machine at home and only answers on your LAN or VPN. Discovery is passive: it never connects
to a device and never reads anyone's traffic.

Spectra is built in three phases, each working on its own before the next starts:

| Phase | What it is | Folder | Status |
|---|---|---|---|
| **1. Capture** | LiDAR mesh + video → Gaussian splat, in one shared world frame, compressed for the web | [`capture/`](capture/README.md) | Built, tested on a synthetic house |
| **2. Viewer** | React + three.js + Spark viewer: orbit and walk, mesh ↔ splat scan-line transition, HUD, rooms | [`viewer/`](viewer/README.md) | Built, verified in the browser |
| **3. Devices** | Wi-Fi and BLE discovery, positioning, live WebSocket feed, device UI, Docker deployment | [`backend/`](backend/README.md) | Built, verified end to end against a simulated home |

> [!NOTE]
> The screenshots below show the synthetic demo house and the built-in simulator. Spectra hasn't yet been run against
> a real scan, a real LAN or real ESPresense nodes. See [Roadmap](#roadmap) for what's left.

## Features

**The house**
- Gaussian-splat "realistic" mode and a clean wireframe "mesh" mode, joined by a scan-line transition.
- Orbit (dollhouse with per-floor cutaway) and first-person walk with collision against the scan, on desktop and touch.
- Rooms you draw on the floor plan, a minimap, a compass, and automatic quality scaling.

**Devices**
- **Wi-Fi:** ARP, DHCP broadcasts (names and device types), mDNS and SSDP. Vendors come from the IEEE MAC registry.
  Names, types and locations can be imported from NetPulse monitoring.
- **Bluetooth:** RSSI from [ESPresense](https://espresense.com/) nodes over MQTT. Devices that rotate their MAC address
  are grouped by advertisement fingerprint and marked *unverified* until you claim them.
- **Positioning:** weighted trilateration with a shared range scale, robust down-weighting of blocked paths, a
  room-confinement rule and an adaptive Kalman filter. Pinned devices calibrate the nodes. Falls back to room level, or
  "near a node", when the signal can't support a fix.
- Cyan for Wi-Fi, violet for Bluetooth. The ring size follows signal strength, the pulse speed follows traffic, and
  idle devices dim.

**Tools**
- A details panel with a signal-history chart (per node for BLE, activity for Wi-Fi), owner tags, linking a phone's
  Wi-Fi and Bluetooth identities, and a **Block in Sinkhole** button.
- An animated alert when a new device joins, with a quiet learning period on first start.
- A **24-hour timeline** that replays positions and events.
- **Drag-to-pin** any marker, or pin a device that has no position yet from the floor plan.

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/assets/screenshots/bluetooth-details.png" alt="Details panel for a phone, with per-node Bluetooth signal history and a room-level accuracy ring"></td>
    <td width="50%"><img src="docs/assets/screenshots/wifi-details.png" alt="Details panel for a TV, with six hours of network activity"></td>
  </tr>
  <tr>
    <td><sub><b>Bluetooth device:</b> RSSI per ESPresense node. The ring shows how sure the position is (here room level, ±3.6 m).</sub></td>
    <td><sub><b>Wi-Fi device:</b> activity per minute, how it was discovered (ARP, mDNS, SSDP), vendor and model, pin and block actions.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/screenshots/timeline.png" alt="24-hour timeline replaying device positions"></td>
    <td><img src="docs/assets/screenshots/new-device-alert.png" alt="New Wi-Fi device alert sliding in over the house"></td>
  </tr>
  <tr>
    <td><sub><b>Timeline:</b> scrub or replay the last 24 hours; marks show joins and alerts.</sub></td>
    <td><sub><b>New-device alert:</b> a guest phone with a randomised MAC joins the Wi-Fi.</sub></td>
  </tr>
  <tr>
    <td><img src="docs/assets/screenshots/walk-mode.png" alt="First-person walk mode with device orbs visible through walls"></td>
    <td><img src="docs/assets/screenshots/scan-transition.png" alt="Scan line sweeping from the wireframe mesh to the Gaussian splat"></td>
  </tr>
  <tr>
    <td><sub><b>Walk mode:</b> first person at eye height; devices behind walls stay visible.</sub></td>
    <td><sub><b>Mesh → realistic:</b> the scan line reveals the splat (here a synthetic test splat).</sub></td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <img src="docs/assets/screenshots/phone-home.png" alt="Spectra on a phone" width="24%">
      &nbsp;
      <img src="docs/assets/screenshots/phone-devices.png" alt="Device list on a phone" width="24%">
      <br><sub><b>On a phone:</b> touch orbit and walk, and the device list as a sheet.</sub>
    </td>
  </tr>
</table>

## How it works

```mermaid
flowchart LR
  subgraph capture["1 · Capture (once, on a GPU PC)"]
    lidar["LiDAR scan"] --> pipe["spectra-capture<br/>mesh · COLMAP · gsplat · align"]
    video["Video walkthrough"] --> pipe
  end
  pipe --> scene[("Scene<br/>mesh.glb · splat.spz · scene.json")]

  subgraph home["3 · Home server (Docker, host network)"]
    wifi["Wi-Fi discovery<br/>ARP · DHCP · mDNS · SSDP"] --> hub["spectra-server<br/>FastAPI · SQLite"]
    broker["Mosquitto"] --> hub
    netpulse["NetPulse<br/>CSV + webhook"] --> hub
    hub <--> sinkhole["Sinkhole<br/>DNS stats + block"]
  end

  nodes["ESP32 nodes<br/>ESPresense"] -- "RSSI over MQTT" --> broker
  scene --> hub
  hub -- "REST + WebSocket" --> viewer["2 · Viewer<br/>React · three.js · Spark"]
```

Every part shares one world frame: **Y-up, right-handed, metres, ground floor at y = 0, walls aligned to X/Z**. Device
pins, node positions, room outlines and position history are all stored in it, so a later re-scan only needs aligning to
the old one.

**Where a Bluetooth device is.** Each node's RSSI becomes a distance from a path-loss model (with a penalty per floor
slab). Fresh ranges from 3 or more nodes are solved with Levenberg-Marquardt. The fix is confined to the loudest node's
room when that node clearly wins, then smoothed by a Kalman filter that relaxes while the device moves. With too little
signal, the device falls back to room level. Accuracy on the simulated two-storey house (`backend/tests/test_sim.py`):

| Radio conditions | Median error | 90th percentile | Right floor | Right room |
|---|---|---|---|---|
| Path-loss model matches, 2.5 dB noise | 1.0 m | 2.4 m | 98% | 89% |
| 6 dB walls, 15 dB slab, ±3 dB node bias, no calibration | 2.3 m | 4.3 m | 98% | 69% |

The full write-up is in [backend/README.md](backend/README.md#how-positions-are-worked-out).

## Quick start

### Try it with the simulator (Windows, no network needed)

Requirements: Python 3.12+, Node 20+, ffmpeg.

```powershell
# 1. Build the synthetic demo house
cd capture
.\scripts\setup.ps1
.\.venv\Scripts\spectra-capture demo  --scene demo
.\.venv\Scripts\spectra-capture mesh  --scene demo --input raw/lidar_demo.ply
.\.venv\Scripts\spectra-capture align --scene demo --auto
.\.venv\Scripts\spectra-capture web   --scene demo

# 2. Start the backend with a simulated home (5 nodes, ~20 devices, a phone walking between floors)
cd ..\backend
py -3.14 -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
.\.venv\Scripts\spectra-server oui-update
.\.venv\Scripts\spectra-server --sim
```

In a second terminal:

```powershell
cd viewer
npm install
npm run dev:live
```

Open <http://localhost:5173/?scene=demo> and enter the pairing key printed in the server log.

### Run it at home (Docker)

On an always-on Linux machine on your LAN:

```bash
git clone https://github.com/HighSkai/spectra.git && cd spectra
cp .env.example .env              # set SPECTRA_SUBNET, SPECTRA_SCENE and passwords
# create the two Mosquitto users (see backend/README.md), then:
docker compose up -d --build
docker compose logs spectra | grep "pair a browser"
```

Open the printed `http://<server-ip>:8420/#key=…` link once in each browser to pair it. Then:
- [flash the ESPresense nodes](backend/README.md#espresense-nodes);
- optionally connect [NetPulse](backend/README.md#netpulse) and [Sinkhole](backend/README.md#sinkhole).

### Scan your own home

[capture/README.md](capture/README.md) covers the LiDAR scan, the video walkthrough, COLMAP, training on an 8 GB GPU and
aligning everything into one frame.

## Privacy and security

Spectra is for **your own network only**. The code enforces that:

| Rule | How it's enforced |
|---|---|
| Your network only | Discovery stays off until `SPECTRA_SUBNET` names your home network. It only runs while the server has an address in it, and active scanning pauses if the gateway's MAC changes. |
| Passive only | It listens to ARP, DHCP, mDNS and SSDP, and never connects to a device. ESPresense nodes scan passively with GATT queries left empty. Spectra's MQTT account is read-only. |
| LAN or VPN only | Requests from public addresses are refused. Unknown host names are rejected, which blocks DNS rebinding. Cross-origin WebSockets are refused. |
| Paired browsers only | Each browser is paired once with a key and gets an HttpOnly, SameSite=strict cookie. Pairing attempts are rate-limited. |
| Minimal privileges | The container's root filesystem is read-only, with only `NET_RAW`, `NET_BIND_SERVICE` and `DAC_OVERRIDE`. |
| Short memory | History of devices you haven't claimed is kept for 24 h; your own devices for 7 days. |

## Tech stack

| Area | Choice |
|---|---|
| Capture | Python, COLMAP, [gsplat](https://github.com/nerfstudio-project/gsplat) (MCMC), gltfpack, splat-transform → SPZ |
| Viewer | React, react-three-fiber, three.js, [Spark](https://sparkjs.dev/) splats, three-mesh-bvh, pmndrs postprocessing, zustand, Vite |
| Backend | Python, FastAPI, SQLite (WAL), aiomqtt, python-zeroconf, numpy |
| Infrastructure | Docker Compose, Eclipse Mosquitto, ESPresense on ESP32 |

The reasons behind each choice are in [docs/decisions.md](docs/decisions.md).

## Repository layout

```
capture/    Phase 1: capture pipeline (Python package spectra_capture, CLI spectra-capture)
viewer/     Phases 2-3: browser viewer (Vite + React + react-three-fiber + Spark)
backend/    Phase 3: server (Python package spectra_server, CLI spectra-server) + Dockerfile
deploy/     Mosquitto config and ACL
docs/       design decisions, protocol notes, README assets
compose.yaml, .env.example   home-server deployment
scenes/     per-scene data (scans, training output, web assets); not in git
```

## Testing

| Component | Command | Tests |
|---|---|---|
| Capture | `cd capture; .\.venv\Scripts\python -m pytest` | 23 |
| Backend | `cd backend; .\.venv\Scripts\python -m pytest` | 32 |
| Viewer | `cd viewer; npm run typecheck; npm test` | 22 |

The backend tests include the whole simulated house, a fake NetPulse, a fake Sinkhole WebSocket and a small MQTT
broker, so they need no network.

## Roadmap

- [x] Phase 1: capture pipeline (mesh, splat, alignment, web export)
- [x] Phase 2: viewer (orbit, walk, transition, rooms, HUD)
- [x] Phase 3: device discovery, BLE positioning, live UI, Docker deployment
- [ ] Deploy on the home server and flash the ESPresense nodes
- [ ] First real scan of the house (COLMAP + GPU training)
- [ ] Calibrate positioning against the real house
- [ ] A Sinkhole DNS backend that implements [per-device blocking](docs/sinkhole-protocol.md)

Not verified yet: the Docker image, discovery on a real LAN, real ESPresense nodes, a real NetPulse instance and a real
phone. The component READMEs list exactly what has and hasn't been verified.

## Documentation

- [Capture pipeline](capture/README.md): setup, scanning tips, workflow, alignment, troubleshooting
- [Viewer](viewer/README.md): controls, scene format, performance, tests
- [Backend](backend/README.md): deployment, ESPresense, NetPulse, Sinkhole, API, positioning
- [Sinkhole per-device blocking](docs/sinkhole-protocol.md): the protocol extension Spectra proposes
- [Design decisions](docs/decisions.md)
- [Changelog](CHANGELOG.md)

## License

This is a private repository. No open-source license has been chosen, so all rights are reserved by default.
