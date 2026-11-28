# Spectra Phase 3: backend

This backend runs in Docker on the EliteBook. It finds the devices on your network and places Bluetooth devices in
the house, using RSSI from ESPresense nodes. It keeps 24 h (or more) of history in SQLite and streams everything live
to the viewer over a WebSocket. It also serves the viewer and the Phase 1 scene files, so on the LAN Spectra is a
single address: `http://elitebook:8420`.

```
 ESP32 nodes (ESPresense) ──MQTT──► Mosquitto ──► ┌──────────────────────────────┐
 LAN: ARP · DHCP broadcasts · mDNS · SSDP ──────► │ spectra-server (FastAPI)     │ ──WS /api/live──► viewer
 NetPulse: CSV export + webhook ────────────────► │ hub → locate → SQLite        │ ◄─REST /api/...── (pin, block, …)
 Sinkhole: clients, DNS activity, block ◄──────►  └──────────────────────────────┘
```

## Ground rules, and how the code keeps them

| Your rule | What enforces it |
| --- | --- |
| Devices on **my** network only | ARP, DHCP, mDNS and SSDP stay **off** until `SPECTRA_SUBNET` names your network. They run only while the EliteBook has an address inside it. Any address outside the subnet is never recorded. The gateway's MAC is remembered the first time; if it changes (you're on another network), active discovery pauses. |
| Passive scanning only, no sniffing | Nothing runs in promiscuous mode, and no unicast traffic of anyone else's is read. DHCP: Spectra only listens to the broadcasts every device on the LAN receives anyway, and never answers them. SSDP: announcement headers only; device description XML is never fetched. mDNS: multicast queries and their answers. |
| No connecting to devices that aren't mine | Spectra opens no connection to any device. ARP is a "who has this address?" on your own segment. ESPresense scans passively by default (`p.passive = 1` in its source). Its `query` setting, empty by default, is the only thing that would connect, so leave it empty. The broker ACL makes Spectra's MQTT account **read-only**, so it can't change node settings either. |
| LAN-only, optional VPN | Requests from anything but private and VPN ranges get 403 (`SPECTRA_ALLOW`). Unknown host names get 421, which blocks DNS rebinding. Each browser is paired once with a key, so guests on your Wi-Fi can't open the house scan. |

What Bluetooth necessarily sees: every BLE device in range, including neighbours' and passers-by's. Spectra limits
this in three ways:
- History of devices you haven't marked as **Mine** is kept for 24 h only (`SPECTRA_KEEP_UNCLAIMED_H`).
- Unclaimed BLE devices not seen for that long are forgotten.
- Faint, unverified fingerprints and anything placed outside the walls are hidden in the viewer by default.

## Run it on the EliteBook

Requirements: Docker with the compose plugin. Copy the repo over (`git clone` or `rsync -a Spectra/ elitebook:Spectra/`).

```bash
cd Spectra
cp .env.example .env          # set SPECTRA_SUBNET, SPECTRA_SCENE and the passwords
# Mosquitto users: one for the nodes, a read-only one for Spectra (passwords of your choice)
docker run --rm -v "$PWD/deploy/mosquitto:/m" eclipse-mosquitto:2 sh -c \
  'touch /m/passwd && mosquitto_passwd -b /m/passwd espresense NODE_PASSWORD && mosquitto_passwd -b /m/passwd spectra SPECTRA_PASSWORD'
docker compose up -d --build
docker compose logs spectra | grep "pair a browser"
```

Open the printed `http://<elitebook-ip>:8420/#key=…` link once in each browser you use (phone included). It pairs that
browser and removes the key from the address bar. `docker compose exec spectra spectra-server key` prints the key
again.

The container uses host networking, because ARP, DHCP, mDNS and SSDP only exist on the real LAN. Its capabilities are
cut down to `NET_RAW` (ARP), `NET_BIND_SERVICE` (UDP 67 to hear DHCP broadcasts) and `DAC_OVERRIDE` (saving rooms into
your scene files), and its root filesystem is read-only. Data lives in `./data/spectra.db`.

**VPN.** Reach it over your VPN at the same address. Tailscale (100.64/10) and private-range WireGuard subnets are
allowed already; add any other range to `SPECTRA_ALLOW`. Don't forward port 8420 on the router: requests from public
addresses are refused anyway.

## ESPresense nodes

1. Flash each ESP32 from <https://espresense.com/firmware> (web installer, Chrome/Edge over USB). Join your Wi-Fi in
   the node's captive portal.
2. In the node's web page, Settings:
   - **Room**: one per node, named after the room (`kitchen`, `living_room`). Spectra matches these to your room
     names until you place the node.
   - **MQTT**: host = the EliteBook's IP, port 1883, user `espresense` and its password.
   - **Query**: leave **empty**. Device queries open connections to devices.
   - **Known IRKs** (`known_irks`, optional): the identity keys of *your own* Apple devices. With these, ESPresense
     reports them as `irk:…` and Spectra can follow your iPhone even though its Bluetooth address changes every few
     minutes. Without them, Apple devices show up as unidentified fingerprints. The ESPresense docs explain how to get
     your own IRKs.
3. In the viewer: **Devices → Nodes → Place**, then click where the node sits on the floor (switch floors with the
   floor buttons first). Trilateration needs at least 3 placed nodes that can hear a device; with fewer, the device
   shows at room level.
4. **Calibrate (optional, recommended).** Pin a few Bluetooth devices that never move (a beacon, a tag on a shelf,
   the TV remote's dock): select one, then **Pin on map**. Every 15 s Spectra records distance/RSSI pairs from each
   node that hears a pinned device, and every 10 minutes it fits that node's offset and path-loss exponent. The
   Nodes tab shows the fit.

## NetPulse

NetPulse has no JSON API, so Spectra uses two things it already offers. Nothing in NetPulse changes.

- **Inventory.** In NetPulse, **settings → Users**, add a *viewer* account for Spectra. Sign in with it once in a
  browser to set its password. Set `SPECTRA_NETPULSE_URL`, `_USER` and `_PASSWORD`. If NetPulse uses HTTPS (its
  default), download its certificate authority from NetPulse's access page into `./data/netpulse-ca.pem` and set
  `SPECTRA_NETPULSE_CA=/data/netpulse-ca.pem`.
  - Every 5 minutes Spectra downloads `/devices/export.csv` and takes names, types, vendors, models and locations.
    A location matching a room name places the device in that room.
  - Rows for things outside your subnet (online services) are skipped.
  - After a failed sign-in Spectra waits 30 minutes, so it never trips NetPulse's sign-in throttle.
- **Alerts.** In NetPulse, **settings → Alerts → Webhook**, paste the URL printed at start-up,
  `http://<elitebook>:8420/api/integrations/netpulse/<secret>`. Down, degraded, recovered and new-device alerts then
  show on the device. The secret in the path is the only credential, so keep that URL private.

NetPulse runs on Windows (the G14); while it's off, Spectra just shows NetPulse as unreachable.

## Sinkhole

Set `SPECTRA_SINKHOLE_URL` to the API base of Sinkhole's backend (the one that answers `/snapshot` and `/stream`).
Spectra then:
- names devices from Sinkhole's clients;
- uses DNS queries per minute as each device's traffic, which sets its pulse speed;
- powers the **Block in Sinkhole** button (two-step confirm), through the two commands described in
  [docs/sinkhole-protocol.md](../docs/sinkhole-protocol.md).

Sinkhole doesn't have a real backend yet. Until it does, the button stays disabled and says why.

## Development on Windows (no network needed)

```powershell
cd backend
py -3.14 -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
.\.venv\Scripts\spectra-server oui-update     # vendor list into .\data (Docker ships it)
.\.venv\Scripts\spectra-server --sim          # a simulated home on the demo scene, port 8420
```

In a second terminal: `cd viewer; npm run dev:live`, then open <http://localhost:5173/?scene=demo>. The pairing key is
in the server log.

The simulator feeds made-up ESPresense messages through the real parser:
- 5 nodes;
- a phone walking a loop through both floors, with a watch next to it;
- a beacon, a tag and a laptop that stay put;
- a passer-by outside, and a neighbour's TV;
- Wi-Fi devices announcing themselves over mDNS, SSDP and DHCP, DNS activity, and a guest phone that joins after 50 s.

`--sim` touches no network and uses its own database (`data/sim.db`).

## API

| Route | |
| --- | --- |
| `GET /api/health`, `GET /api/session`, `POST /api/pair {key}` | public |
| `GET /api/scenes`, `GET /scenes/<name>/<file>`, `PUT /api/scenes/<name>/rooms` | the viewer's Phase 2 contract |
| `GET /api/devices`, `GET/PATCH/DELETE /api/devices/<id>` | PATCH takes `name`, `owner` (mine/guest/unknown), `hidden`, `notes`, `category`, `linkId` |
| `PUT/DELETE /api/devices/<id>/pin` | `{x, z, floor, y?}` |
| `POST/DELETE /api/devices/<id>/block` | Sinkhole block/unblock |
| `GET /api/devices/<id>/history?hours=24` | RSSI per node (10 s buckets), activity per minute, positions, events |
| `GET /api/timeline?hours=24` | every device's positions and the events, for the scrubber |
| `GET /api/nodes`, `PATCH/DELETE /api/nodes/<id>` | `{name?, position: {x, z, floor, y?} or null}` |
| `GET /api/status` | each source's state |
| `WS /api/live` | `hello` snapshot, then `devices`, `device-new`, `device-removed`, `nodes`, `status`, `event` |
| `POST /api/integrations/netpulse/<secret>` | NetPulse's webhook |

## How positions are worked out

1. **RSSI to distance**, per node: `rssi + offset = rssi@1m − 10·n·log10(d) − 12 dB per floor slab`.
2. **Trilateration** (3 or more placed nodes that reported within 4 s): Levenberg-Marquardt on the floor plane at
   device height. Two refinements:
   - It also solves a scale that all ranges share, since a device's real transmit power is rarely the assumed
     `rssi@1m`.
   - It down-weights ranges much longer than the fit, which are usually blocked by a wall.
3. **Room.** When the loudest node is ≥ 3 dB louder than any node in another room, the fix is kept inside the loudest
   node's room. Walls make "which room" more reliable than "where in the room".
4. **Kalman filter** (constant velocity). Heavy smoothing while a device sits still, light while it moves. Floor
   changes need a clear or repeated win.
5. **Fallbacks.** With fewer nodes, the device is shown at room level if the loudest node is close enough, otherwise
   "near" that node with a wide ring. Unverified fingerprints must be clearly close before Spectra calls them "in the
   room", so a passer-by never lands in your kitchen.

Wi-Fi devices have no RSSI on a consumer router. They're placed by your pin, by a link to their Bluetooth twin
("Follows" in the details panel), by being an ESPresense node, or by a room name in their name or NetPulse location.
Anything else waits in **Not placed yet**.

Accuracy on the simulated house, a moving phone, measured by `tests/test_sim.py`:

| Radio conditions | Median error | 90th percentile | Right floor | Right room |
| --- | --- | --- | --- | --- |
| Path-loss model matches, 2.5 dB noise | 1.0 m | 2.4 m | 98% | 89% |
| 6 dB walls, 15 dB slab, ±3 dB node bias, different exponent, no calibration | 2.3 m | 4.3 m | 98% | 69% |

A real house will differ; pinning still devices to calibrate the nodes is what helps most.

## Tests

```powershell
.\.venv\Scripts\python -m pytest
```

32 tests cover:
- ESPresense parsing and fingerprints;
- trilateration, Kalman and calibration maths;
- the simulated house end to end (accuracy, alerts, history);
- DHCP, ARP, SSDP and mDNS parsing, and the home-network and gateway guards;
- the NetPulse sign-in, CSV and webhook (against a fake NetPulse);
- the Sinkhole protocol (against a fake Sinkhole WebSocket);
- the API: LAN-only, host names, pairing, traversal, rooms, devices, nodes, WebSocket rules;
- aiomqtt against a tiny in-process MQTT broker.

Tested with Python 3.14 and fastapi 0.165, uvicorn 0.54, aiomqtt 2.5.1 (paho-mqtt 2.2), zeroconf 0.154, numpy 2.5,
httpx 0.29, websockets 17.4.

## Not verified yet

- The Docker image and compose file: Docker isn't installed on the G14, so neither has been built or run.
- Real ARP sweeps, DHCP listening, mDNS and SSDP: they need Linux and your home LAN. The G14 may not have been on
  your network, so no discovery ran on it at all. The parsers are tested on captured-format packets.
- Real ESPresense nodes. The topics and fields follow ESPresense's docs and source, and the MQTT client was tested
  against a small broker.
- A real NetPulse (tested against a fake one built from NetPulse's source).
- A real Sinkhole backend, which doesn't exist yet.
