"""BLE positioning: RSSI -> distance -> weighted trilateration -> Kalman filter, with room-level fallback.

Path loss:   rssi + offset = rssi@1m - 10 * n * log10(d)
  rssi@1m  the device's reference power (ESPresense reports it per device)
  offset   per-node correction in dB (antenna, enclosure, mounting)
  n        per-node path-loss exponent (about 2 in open rooms, 3-4 through walls)

Pinning a stationary BLE device gives ground truth: calibrate() fits offset and n for every node
that hears it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..models import Device, Node, Position
from ..scene import House, room_radius

DEFAULT_RSSI1M = -65.0
DEFAULT_EXPONENT = 3.0
FLOOR_LOSS_DB = 12.0  # extra loss through one floor slab (Motley-Keenan); 10-20 dB for real slabs
FRESH_S = 12.0  # readings this old still count for room-level presence
TRILAT_FRESH_S = 4.0  # but trilateration of a moving person only uses recent ones
ROOM_FLOOR_RSSI = -92.0
BLOCKED_K = 2.0  # a range this many sigmas longer than the fit is treated as blocked by a wall
ROOM_MARGIN_DB = 3.0  # how much louder the strongest node must be to decide the room
ROOM_INSET = 0.3  # keep confined fixes this far inside the room's walls
STILL_ACCEL, MOVING_ACCEL = 0.15, 0.9  # Kalman process noise (m/s^2) for still and moving devices


def rssi_to_distance(rssi: float, rssi1m: float, offset: float = 0.0, exponent: float = DEFAULT_EXPONENT) -> float:
    d = 10 ** ((rssi1m - (rssi + offset)) / (10 * exponent))
    return float(min(max(d, 0.2), 30.0))


def _solve(nodes, dist, w, y, q, scale_sigma, iters=30):
    """Levenberg-Marquardt over q = (x, z, log s): ranges are s * dist, with a prior pulling log s to 0."""
    lam = 1e-2

    def residual(q):
        dx, dz = q[0] - nodes[:, 0], q[1] - nodes[:, 2]
        dy = y - nodes[:, 1]
        r = np.sqrt(dx * dx + dy * dy + dz * dz) + 1e-9
        s = math.exp(q[2])
        return r - s * dist, dx, dz, r, s

    def total(res, q):
        return float(np.sum(w * res * res) + (q[2] / scale_sigma) ** 2)

    def system(q, res, dx, dz, r, s):
        J = np.stack([dx / r, dz / r, -s * dist], axis=1)
        A = J.T @ (J * w[:, None])
        A[2, 2] += 1.0 / scale_sigma ** 2
        g = J.T @ (w * res)
        g[2] += q[2] / scale_sigma ** 2
        return A, g

    res, dx, dz, r, s = residual(q)
    cost = total(res, q)
    for _ in range(iters):
        A, g = system(q, res, dx, dz, r, s)
        step = np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-6), -g)
        cand = q + step
        cand[2] = min(max(cand[2], -1.2), 1.2)
        res2, dx2, dz2, r2, s2 = residual(cand)
        cost2 = total(res2, cand)
        if cost2 < cost:
            q, res, dx, dz, r, s, cost = cand, res2, dx2, dz2, r2, s2, cost2
            lam = max(lam / 3, 1e-6)
            if np.linalg.norm(step[:2]) < 1e-3:
                break
        else:
            lam = min(lam * 4, 1e4)
    A, _ = system(q, res, dx, dz, r, s)
    return q, res, A


def trilaterate(nodes: np.ndarray, dist: np.ndarray, sigma: np.ndarray, y: float,
                start: tuple[float, float], scale_sigma: float = 0.25) -> tuple[np.ndarray, np.ndarray, float]:
    """Robust weighted least squares on the floor plane (x, z) at a fixed height y, using 3D distances.

    nodes (N, 3) node positions, dist (N,) estimated ranges, sigma (N,) range std.
    Returns (xz, 2x2 covariance, rms residual in m).

    Two things RSSI ranging always gets wrong are handled here:
      * every range from one device shares a scale error (its real transmit power is rarely the
        rssi@1m assumed), so a common scale s is solved for, with a prior that keeps it near 1
        (scale_sigma is the prior's std of log s: tighter when the device reports its rssi@1m);
      * walls only ever make a signal weaker, so a range that comes out much longer than the fit
        says is most likely blocked. Those are down-weighted (one-sided Huber, three passes).
    """
    base = 1.0 / np.square(sigma)
    w = base.copy()
    q = np.array([start[0], start[1], 0.0], dtype=float)
    if len(dist) < 4:
        scale_sigma = min(scale_sigma, 0.12)  # three ranges can't also pin down a scale
    for _ in range(3):
        q, res, A = _solve(nodes, dist, w, y, q, scale_sigma)
        k = BLOCKED_K * sigma
        blocked = res < -k  # fitted range shorter than measured: the signal arrived weaker than expected
        w = base * np.where(blocked, np.square(k / np.maximum(np.abs(res), 1e-6)), 1.0)
    dof = max(len(dist) - 2, 1)
    chi = float(np.sum(w * res * res)) / dof
    try:
        cov = np.linalg.inv(A + 1e-6 * np.eye(3))[:2, :2] * max(1.0, chi)
    except np.linalg.LinAlgError:
        cov = np.eye(2) * 25.0
    rms = float(math.sqrt(np.mean(res * res)))
    return q[:2], cov, rms


@dataclass
class Kalman2D:
    """Constant-velocity filter on (x, z). Measurements are trilateration fixes with their covariance."""
    x: np.ndarray
    P: np.ndarray
    t: float
    accel: float = 0.8  # m/s^2: how hard people change speed and direction

    @classmethod
    def start(cls, xz: np.ndarray, cov: np.ndarray, t: float) -> Kalman2D:
        P = np.zeros((4, 4))
        P[:2, :2] = cov
        P[2, 2] = P[3, 3] = 1.0
        return cls(np.array([xz[0], xz[1], 0.0, 0.0]), P, t)

    def predict(self, t: float) -> None:
        dt = min(max(t - self.t, 0.0), 5.0)
        self.t = t
        if dt == 0:
            return
        F = np.eye(4)
        F[0, 2] = F[1, 3] = dt
        q = self.accel ** 2
        dt2, dt3, dt4 = dt * dt, dt ** 3, dt ** 4
        Q = q * np.array([[dt4 / 4, 0, dt3 / 2, 0], [0, dt4 / 4, 0, dt3 / 2],
                          [dt3 / 2, 0, dt2, 0], [0, dt3 / 2, 0, dt2]])
        self.x = F @ self.x
        self.P = F @ self.P @ F.T + Q

    def update(self, z: np.ndarray, R: np.ndarray) -> float:
        H = np.zeros((2, 4))
        H[0, 0] = H[1, 1] = 1.0
        y = z - H @ self.x
        S = H @ self.P @ H.T + R
        d2 = float(y @ np.linalg.solve(S, y))
        if d2 > 16.0:  # an outlier fix: trust it less instead of jumping
            R = R * (d2 / 16.0)
            S = H @ self.P @ H.T + R
        K = self.P @ H.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        self.P = (np.eye(4) - K @ H) @ self.P
        return d2

    @property
    def pos(self) -> np.ndarray:
        return self.x[:2]

    @property
    def speed(self) -> float:
        return float(np.hypot(self.x[2], self.x[3]))

    @property
    def accuracy(self) -> float:
        return float(math.sqrt(max((self.P[0, 0] + self.P[1, 1]) / 2, 0.0)))


@dataclass
class _Track:
    kf: Kalman2D | None = None
    floor: int | None = None
    pending_floor: int | None = None
    pending_count: int = 0
    method: str | None = None
    trail: list[tuple[float, float, float]] = field(default_factory=list)  # (t, x, z) for the last ~20 s

    def remember(self, t: float, x: float, z: float) -> None:
        self.trail.append((t, x, z))
        while self.trail and t - self.trail[0][0] > 20:
            self.trail.pop(0)

    def speed(self) -> float:
        """Speed over the last ~10 s of fixes. Steadier than the filter's velocity for things that sit still."""
        if len(self.trail) < 2:
            return 0.0
        t1, x1, z1 = self.trail[-1]
        old = next((p for p in self.trail if t1 - p[0] <= 10.0), self.trail[0])
        dt = t1 - old[0]
        if dt < 4.0:
            return 0.0
        return max(0.0, math.hypot(x1 - old[1], z1 - old[2]) - 0.4) / dt  # 0.4 m of jitter is not movement


@dataclass
class Locator:
    house: House
    tracks: dict[str, _Track] = field(default_factory=dict)

    def forget(self, device_id: str) -> None:
        self.tracks.pop(device_id, None)

    def speed(self, device_id: str) -> float:
        t = self.tracks.get(device_id)
        return t.speed() if t else 0.0

    def estimate(self, device: Device, nodes: dict[str, Node], now: float) -> Position | None:
        track = self.tracks.setdefault(device.id, _Track())
        fresh = []
        for node_id, reading in device.readings.items():
            node = nodes.get(node_id)
            age = now - reading.ts
            if node is None or age > FRESH_S:
                continue
            fresh.append((node, reading, age))
        if not fresh:
            return None
        fresh.sort(key=lambda t: -t[1].rssi)

        floor = self._choose_floor(track, fresh)
        placed = [t for t in fresh if t[0].placed and t[2] <= TRILAT_FRESH_S]
        if len(placed) >= 3:
            return self._trilaterate(device, track, placed, floor, now)
        track.kf = None
        return self._room_level(track, fresh, floor, now, strict=device.identity != "identified")

    def _choose_floor(self, track: _Track, fresh) -> int | None:
        best_node, best_reading, _ = fresh[0]
        candidate = best_node.floor if best_node.placed else self._room_floor(best_node)
        if candidate is None:
            candidate = track.floor if track.floor is not None else (self.house.floors[0].id if self.house.floors else None)
        if track.floor is None:
            track.floor = candidate
        elif candidate != track.floor:
            # Switch floors only when the stronger node on the other floor wins for a few updates
            # in a row, or clearly (6 dB over the best node on the current floor).
            current = [r.rssi for n, r, _ in fresh if (n.floor if n.placed else self._room_floor(n)) == track.floor]
            margin = best_reading.rssi - (max(current) if current else -200.0)
            track.pending_count = track.pending_count + 1 if track.pending_floor == candidate else 1
            track.pending_floor = candidate
            if margin >= 6.0 or track.pending_count >= 4:
                track.floor = candidate
                track.kf = None
                track.pending_floor, track.pending_count = None, 0
        else:
            track.pending_floor, track.pending_count = None, 0
        return track.floor

    def _room_floor(self, node: Node) -> int | None:
        room = self.house.room_named(node.name) or self.house.room_named(node.id)
        return room.floor if room else None

    def _floors_between(self, a: int | None, b: int | None) -> int:
        ids = [f.id for f in self.house.floors]
        if a is None or b is None or a == b or a not in ids or b not in ids:
            return 0 if a == b or a is None or b is None else 1
        return abs(ids.index(a) - ids.index(b))

    def _trilaterate(self, device: Device, track: _Track, placed, floor: int | None, now: float) -> Position:
        y = self.house.device_height(floor)
        pos = np.array([n.pos for n, _, _ in placed], dtype=float)
        dist, sigma = [], []
        for node, reading, age in placed:
            rssi1m = reading.rssi1m if reading.rssi1m is not None else DEFAULT_RSSI1M
            slabs = self._floors_between(node.floor, floor)
            rssi = reading.rssi + FLOOR_LOSS_DB * slabs  # undo the expected loss through each floor
            d = rssi_to_distance(rssi, rssi1m, node.rssi_offset, node.exponent or DEFAULT_EXPONENT)
            s = (0.5 + 0.25 * d) * (1.0 + age / 4.0) * (1.0 + slabs)
            dist.append(d)
            sigma.append(s)
        dist_a, sigma_a = np.array(dist), np.array(sigma)
        w = 1.0 / np.square(dist_a)
        start = (float(np.sum(pos[:, 0] * w) / w.sum()), float(np.sum(pos[:, 2] * w) / w.sum()))
        if track.kf is not None and track.floor == floor:
            start = (float(track.kf.pos[0]), float(track.kf.pos[1]))
        known_power = all(r.rssi1m is not None for _, r, _ in placed)
        xz, cov, rms = trilaterate(pos, dist_a, sigma_a, y, start, 0.15 if known_power else 0.35)
        # Outside: the fit lands well beyond the walls and nothing hears it strongly.
        strongest = max(r.rssi for _, r, _ in placed)
        outside = not self.house.inside(float(xz[0]), float(xz[1]), margin=1.0) and strongest < -72
        cx, cz = self.house.clamp(float(xz[0]), float(xz[1]), margin=2.0 if outside else 0.3)
        confine = None if outside else self._dominant_room(placed, floor)
        if confine is not None:
            cx, cz = inside_point(confine.polygon, cx, cz, ROOM_INSET)
        meas = np.array([cx, cz])
        R = cov + np.eye(2) * (0.35 + 0.5 * rms) ** 2
        ev = np.linalg.eigvalsh(R)
        if ev.max() > 36:
            R = R * (36 / ev.max())
        if track.kf is None:
            track.kf = Kalman2D.start(meas, R, now)
        else:
            # Something sitting still gets averaged hard; something moving is followed closely.
            track.kf.accel = STILL_ACCEL if track.speed() < 0.15 else MOVING_ACCEL
            track.kf.predict(now)
            track.kf.update(meas, R)
        x, z = float(track.kf.pos[0]), float(track.kf.pos[1])
        if confine is not None and not confine.contains(x, z):
            x, z = inside_point(confine.polygon, x, z, ROOM_INSET)
            track.kf.x[0], track.kf.x[1] = x, z
        track.remember(now, x, z)
        room = self.house.room_at(x, z, floor)
        track.method = "trilateration"
        return Position(x, y, z, floor, room.id if room else None, max(track.kf.accuracy, 0.3), "trilateration",
                        outside=outside, ts=now)

    def _node_room(self, node: Node):
        return self.house.room_at(node.x, node.z, node.floor) if node.placed else None

    def _dominant_room(self, placed, floor: int | None):
        """The strongest node's room, when that node is clearly stronger than any node in another room.

        Walls cost a few dB each, so the node in the same room as a device is usually the loudest even
        when the ranges from the other rooms are badly off. Trilateration then only places the device
        inside that room instead of choosing the room.
        """
        ranked = sorted(placed, key=lambda t: -(t[1].rssi + FLOOR_LOSS_DB * self._floors_between(t[0].floor, floor)))
        best_node, best, _ = ranked[0]
        room = self._node_room(best_node)
        if room is None or room.floor != floor:
            return None
        best_rssi = best.rssi
        for node, r, _ in ranked[1:]:
            other = self._node_room(node)
            if other is not None and other.id == room.id:
                continue
            margin = best_rssi - (r.rssi + FLOOR_LOSS_DB * self._floors_between(node.floor, floor))
            return room if margin >= ROOM_MARGIN_DB else None
        return room

    def _room_level(self, track: _Track, fresh, floor: int | None, now: float, strict: bool = False) -> Position | None:
        """Fewer than three placed nodes hear it: say which room, if the strongest node is close enough.

        A device that is only heard faintly is put "near" that node with a wide uncertainty instead of
        in its room: a phone walking past outside should not show up in the kitchen. `strict` (devices
        whose identity is only a fingerprint) asks for a much closer signal before saying "in the room".
        """
        track.trail.clear()
        node, reading, _ = fresh[0]
        if reading.rssi < ROOM_FLOOR_RSSI:
            return None
        rssi1m = reading.rssi1m if reading.rssi1m is not None else DEFAULT_RSSI1M
        d = rssi_to_distance(reading.rssi, rssi1m, node.rssi_offset, node.exponent or DEFAULT_EXPONENT)
        room = self.house.room_at(node.x, node.z, node.floor) if node.placed else None
        room = room or self.house.room_named(node.name) or self.house.room_named(node.id)
        # Unverified fingerprints are often a neighbour's or a passer-by's: they must be clearly close.
        reach = max(2.0, room_radius(room) * 0.7) if strict and room else max(2.5, room_radius(room) * 1.3) if room else 0
        if room and d <= reach:
            cx, cz = room.centroid
            track.method = "room"
            return Position(cx, self.house.device_height(room.floor), cz, room.floor, room.id,
                            room_radius(room), "room", ts=now)
        if node.placed:
            track.method = "near"
            return Position(node.x, self.house.device_height(node.floor), node.z, node.floor, None,
                            max(d, 1.0), "near", ts=now)
        if room:
            cx, cz = room.centroid
            track.method = "near"
            return Position(cx, self.house.device_height(room.floor), cz, room.floor, None, max(d, 2.0), "near",
                            ts=now)
        return None


def inside_point(poly: list[tuple[float, float]], x: float, z: float, inset: float) -> tuple[float, float]:
    """(x, z) if it is inside the polygon, else the nearest point on its edge moved `inset` towards the centre."""
    from ..scene import point_in_polygon, polygon_centroid

    if point_in_polygon(x, z, poly):
        return x, z
    best, bd = (x, z), float("inf")
    for i in range(len(poly)):
        (ax, az), (bx, bz) = poly[i], poly[(i + 1) % len(poly)]
        vx, vz = bx - ax, bz - az
        L2 = vx * vx + vz * vz or 1e-12
        t = min(max(((x - ax) * vx + (z - az) * vz) / L2, 0.0), 1.0)
        px, pz = ax + t * vx, az + t * vz
        d = (px - x) ** 2 + (pz - z) ** 2
        if d < bd:
            best, bd = (px, pz), d
    cx, cz = polygon_centroid(poly)
    dx, dz = cx - best[0], cz - best[1]
    n = math.hypot(dx, dz) or 1.0
    step = min(inset, n * 0.5)
    return best[0] + dx / n * step, best[1] + dz / n * step


def fit_node(samples: list[tuple[float, float]], default_exponent: float = DEFAULT_EXPONENT) -> dict | None:
    """Fit a node's offset and exponent from (distance, rssi - rssi@1m) pairs of pinned devices.

    y = rssi - rssi@1m = -offset - 10 n log10(d). With distances that differ enough, both are fitted;
    otherwise the exponent stays at its default and only the offset is fitted.
    """
    pts = [(d, y) for d, y in samples if d > 0.15 and math.isfinite(y)]
    if len(pts) < 8:
        return None
    L = np.log10(np.array([p[0] for p in pts]))
    Y = np.array([p[1] for p in pts])
    if L.max() - L.min() >= 0.15:
        b, a = np.polyfit(L, Y, 1)
        n = float(min(max(-b / 10.0, 1.6), 5.0))
        offset = float(-(np.mean(Y) + 10 * n * np.mean(L)))
        fitted = "offset+exponent"
    else:
        n = default_exponent
        offset = float(-np.mean(Y + 10 * n * L))
        fitted = "offset"
    offset = float(min(max(offset, -20.0), 20.0))
    rmse = float(np.sqrt(np.mean((Y - (-offset - 10 * n * L)) ** 2)))
    return {"offset": offset, "exponent": n, "rmse_db": rmse, "samples": len(pts), "fitted": fitted}
