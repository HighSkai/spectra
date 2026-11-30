"""Bring a LiDAR mesh into the Spectra world frame and find its floors.

World frame: Y-up, right-handed, meters. The dominant wall direction is
aligned with the X/Z axes (so the blueprint grid and minimap line up with the
walls), the longer side of the house runs along X, the ground floor sits at
y = 0 and the footprint is centred on the origin.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import trimesh

from . import log
from .geometry import Similarity, rot_x, rot_y, rot_z

UP_ROTATIONS = {
    "+y": np.eye(3),
    "-y": rot_x(180),
    "+z": rot_x(-90),
    "-z": rot_x(90),
    "+x": rot_z(90),
    "-x": rot_z(-90),
}
UNITS = {"m": 1.0, "cm": 0.01, "mm": 0.001, "in": 0.0254, "ft": 0.3048}


@dataclass
class Floor:
    index: int
    elevation: float   # floor surface height (m)
    ceiling: float     # typical ceiling height above the world origin (m)
    area: float        # up-facing floor area found at this level (m^2)


def load_mesh(path: str | Path) -> trimesh.Trimesh:
    """Load any mesh format trimesh understands as one clean triangle mesh (geometry only)."""
    loaded = trimesh.load(str(path), force="mesh", process=False)
    if not isinstance(loaded, trimesh.Trimesh) or len(loaded.faces) == 0:
        raise ValueError(f"{path}: no triangle geometry found")
    mesh = trimesh.Trimesh(vertices=np.asarray(loaded.vertices, dtype=np.float64),
                           faces=np.asarray(loaded.faces, dtype=np.int64), process=True)
    mesh.update_faces(mesh.nondegenerate_faces())
    mesh.remove_unreferenced_vertices()
    return mesh


def detect_up(mesh: trimesh.Trimesh) -> tuple[str, float, dict]:
    """Guess the up axis from where horizontal surfaces (floors + ceilings) are concentrated.

    Floors, tables and beds face up and get scanned well; ceilings face down and
    are usually scanned less, so the sign follows the larger of the two.
    """
    n, a = mesh.face_normals, mesh.area_faces
    stats = {}
    for i, ax in enumerate("xyz"):
        pos = float(a[n[:, i] > 0.95].sum())
        neg = float(a[n[:, i] < -0.95].sum())
        stats[ax] = (pos, neg)
    order = sorted(stats, key=lambda k: -(stats[k][0] + stats[k][1]))
    best, second = order[0], order[1]
    pos, neg = stats[best]
    sign = "+" if pos >= neg else "-"
    total2 = sum(stats[second])
    confidence = min(99.0, (pos + neg) / total2) if total2 > 0 else 99.0
    return sign + best, confidence, stats


def choose_units(mesh: trimesh.Trimesh) -> str:
    diag = float(np.linalg.norm(mesh.bounds[1] - mesh.bounds[0]))
    if diag <= 150:
        return "m"
    if diag <= 15000:
        return "cm"
    return "mm"


def dominant_yaw_deg(mesh: trimesh.Trimesh) -> float:
    """Angle (deg, in [0, 90)) of the dominant wall normal around +Y."""
    n, a = mesh.face_normals, mesh.area_faces
    horiz = np.abs(n[:, 1]) < 0.3
    if horiz.sum() < 10:
        return 0.0
    nx, nz = n[horiz, 0], n[horiz, 2]
    w = a[horiz] * (nx ** 2 + nz ** 2)
    theta = np.degrees(np.arctan2(nz, nx)) % 90.0
    hist, edges = np.histogram(theta, bins=180, range=(0.0, 90.0), weights=w)
    k = np.array([1, 2, 3, 2, 1], dtype=float)
    smooth = np.convolve(np.concatenate([hist[-2:], hist, hist[:2]]), k / k.sum(), mode="valid")
    peak = (edges[np.argmax(smooth)] + 0.25)
    diff = (theta - peak + 45.0) % 90.0 - 45.0
    near = np.abs(diff) < 4.0
    z = np.sum(w[near] * np.exp(1j * np.radians(theta[near]) * 4.0))
    return float(np.degrees(np.angle(z)) / 4.0) % 90.0


def _peaks(hist: np.ndarray, centers: np.ndarray, raw: np.ndarray, min_area: float) -> list[tuple[float, float]]:
    out = []
    for i in range(1, len(hist) - 1):
        if hist[i] >= hist[i - 1] and hist[i] > hist[i + 1]:
            lo, hi = max(0, i - 2), min(len(raw), i + 3)
            area = float(raw[lo:hi].sum())
            if area >= min_area:
                h = float(np.average(centers[lo:hi], weights=raw[lo:hi] + 1e-12))
                out.append((h, area))
    return out


def detect_floors(mesh: trimesh.Trimesh, bin_m: float = 0.05, min_story: float = 2.0) -> list[Floor]:
    """Find floor levels (large up-facing slabs >= min_story apart) and their ceilings."""
    n, a, c = mesh.face_normals, mesh.area_faces, mesh.triangles_center
    ys = c[:, 1]
    lo, hi = float(ys.min()), float(ys.max())
    edges = np.arange(lo - bin_m, hi + 2 * bin_m, bin_m)
    centers = 0.5 * (edges[:-1] + edges[1:])
    up, down = n[:, 1] > 0.9, n[:, 1] < -0.9
    hu, _ = np.histogram(ys[up], bins=edges, weights=a[up])
    hd, _ = np.histogram(ys[down], bins=edges, weights=a[down])
    k = np.array([0.25, 0.5, 0.25])
    su, sd = np.convolve(hu, k, "same"), np.convolve(hd, k, "same")

    def refine(peaks, sel):
        out = []
        for h, area in peaks:
            m = sel & (np.abs(ys - h) < 2 * bin_m)
            out.append((float(np.average(ys[m], weights=a[m])) if m.any() else h, area))
        return out

    up_peaks = refine(_peaks(su, centers, hu, max(0.5, 0.02 * hu.sum())), up)
    if not up_peaks:
        return [Floor(0, lo, hi, 0.0)]
    largest = max(p[1] for p in up_peaks)
    levels: list[tuple[float, float]] = []
    for h, area in sorted(up_peaks):
        if not levels:
            if area >= 0.3 * largest:
                levels.append((h, area))
        elif h - levels[-1][0] >= min_story and area >= 0.25 * levels[0][1]:
            levels.append((h, area))

    down_peaks = refine(_peaks(sd, centers, hd, max(0.3, 0.01 * hd.sum())), down)
    floors = []
    for i, (h, area) in enumerate(levels):
        top = levels[i + 1][0] if i + 1 < len(levels) else hi + bin_m
        cands = [(dh, da) for dh, da in down_peaks if h + 1.8 <= dh <= top + 0.05]
        ceiling = max(cands, key=lambda p: p[1])[0] if cands else min(h + 2.6, top)
        floors.append(Floor(i, round(h, 3), round(ceiling, 3), round(area, 2)))
    return floors


@dataclass
class MeshNormalization:
    source: str
    up: str
    up_confidence: float
    units: str
    yaw_deg: float
    transform: Similarity
    floors: list[Floor]
    bounds: list[list[float]]
    triangles: int
    area_m2: float

    def to_json(self) -> dict:
        return {
            "source": self.source,
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "frame": {"up": "+y", "units": "meters", "handedness": "right"},
            "detected": {"up": self.up, "up_confidence": round(self.up_confidence, 2),
                         "units": self.units, "yaw_deg": round(self.yaw_deg, 3)},
            "transform": self.transform.to_json(),
            "floors": [asdict(f) for f in self.floors],
            "bounds": {"min": self.bounds[0], "max": self.bounds[1]},
            "triangles": self.triangles,
            "area_m2": round(self.area_m2, 2),
        }


def normalize_mesh(mesh: trimesh.Trimesh, source: str, up: str = "auto", units: str = "auto",
                   square: bool = True, is_gltf: bool = False) -> tuple[trimesh.Trimesh, MeshNormalization]:
    """Return a copy of the mesh in the world frame plus a description of what was done."""
    det_up, conf, stats = detect_up(mesh)
    if up == "auto":
        up = det_up
        if is_gltf and det_up[1] != "y":
            log.warn(f"glTF is Y-up by spec but horizontal surfaces suggest {det_up}; using {det_up} "
                     "(override with --up +y)")
        elif is_gltf:
            up = "+y" if det_up == "+y" or stats["y"][0] >= 0.5 * stats["y"][1] else det_up
    if up not in UP_ROTATIONS:
        raise ValueError(f"--up must be one of {sorted(UP_ROTATIONS)} or auto")
    if units == "auto":
        units = choose_units(mesh)
    if units not in UNITS:
        raise ValueError(f"--units must be one of {sorted(UNITS)} or auto")

    sim = Similarity(UNITS[units], UP_ROTATIONS[up], np.zeros(3))
    work = mesh.copy()
    work.apply_transform(sim.matrix())

    yaw = 0.0
    if square:
        yaw = dominant_yaw_deg(work)
        R = rot_y(yaw)
        ext = np.ptp(work.vertices @ R.T, axis=0)
        if ext[2] > ext[0]:
            yaw = (yaw + 90.0) % 360.0
            R = rot_y(yaw)
        step = Similarity(1.0, R, np.zeros(3))
        work.apply_transform(step.matrix())
        sim = step @ sim

    floors = detect_floors(work)
    b = work.bounds
    shift = np.array([-(b[0, 0] + b[1, 0]) / 2, -floors[0].elevation, -(b[0, 2] + b[1, 2]) / 2])
    move = Similarity(1.0, np.eye(3), shift)
    work.apply_transform(move.matrix())
    sim = move @ sim
    floors = [Floor(f.index, round(f.elevation + shift[1], 3) + 0.0, round(f.ceiling + shift[1], 3), f.area)
              for f in floors]

    info = MeshNormalization(
        source=source, up=up, up_confidence=conf, units=units, yaw_deg=yaw, transform=sim,
        floors=floors, bounds=[work.bounds[0].round(4).tolist(), work.bounds[1].round(4).tolist()],
        triangles=int(len(work.faces)), area_m2=float(work.area),
    )
    return work, info


def save_world_mesh(mesh: trimesh.Trimesh, info: MeshNormalization, glb_path: Path, ply_path: Path,
                    json_path: Path) -> None:
    glb_path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(str(glb_path), file_type="glb", include_normals=True)
    mesh.export(str(ply_path), file_type="ply")
    json_path.write_text(json.dumps(info.to_json(), indent=2), encoding="utf-8")


def build_world_mesh(paths, src: Path, up: str = "auto", units: str = "auto",
                     square: bool = True) -> tuple[trimesh.Trimesh, MeshNormalization]:
    """Load a LiDAR export, bring it into the world frame, report it, and save world/mesh_world.*."""
    log.step(f"Loading {src.name}")
    mesh = load_mesh(src)
    log.info(f"{len(mesh.faces):,} triangles, {len(mesh.vertices):,} vertices")
    world, info = normalize_mesh(mesh, str(src), up=up, units=units, square=square,
                                 is_gltf=src.suffix.lower() in (".glb", ".gltf"))
    log.info(f"up axis {info.up} (confidence {info.up_confidence:.1f}), units {info.units}, "
             f"wall alignment {info.yaw_deg:.1f} deg")
    log.info(floors_summary(info.floors))
    size = np.array(info.bounds[1]) - np.array(info.bounds[0])
    log.info(f"size {size[0]:.2f} x {size[1]:.2f} x {size[2]:.2f} m (x, y, z), area {info.area_m2:.0f} m^2")
    warn = story_height_warning(info.floors)
    if warn:
        log.warn(warn)
    save_world_mesh(world, info, paths.world_mesh_glb, paths.world_mesh_ply, paths.world_info)
    log.ok(f"world mesh: {paths.world_mesh_glb}")
    return world, info


def story_height_warning(floors: list[Floor]) -> str | None:
    h = floors[0].ceiling - floors[0].elevation
    if not (1.9 <= h <= 4.5):
        return (f"ground-floor ceiling height is {h:.2f} m, which is unusual - check --units "
                f"(detected) or --up")
    return None


def sample_surface(mesh: trimesh.Trimesh, count: int, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    pts, fidx = trimesh.sample.sample_surface(mesh, count, seed=seed)
    return np.asarray(pts), mesh.face_normals[fidx]


def floors_summary(floors: list[Floor]) -> str:
    return "; ".join(f"floor {f.index}: y={f.elevation:.2f} m, ceiling {f.ceiling:.2f} m, "
                     f"{f.area:.0f} m^2" for f in floors)
