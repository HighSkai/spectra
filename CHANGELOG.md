# Changelog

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
