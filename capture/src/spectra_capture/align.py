"""Put the trained splat into the mesh's world frame.

Two ways to get an initial guess, both refined with scale-aware ICP:

* points: >= 3 matching points picked by hand in both captures (most reliable)
* auto:   match the dominant wall/floor directions of both captures, try all 24
          axis assignments, estimate scale from the robust bounding boxes and
          keep the candidate that ICP fits best

The result is a similarity transform (scale, rotation, translation) from the
splat's own frame to the world frame, saved as align/transform.json.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from . import log, plyio
from .gaussians import Gaussians
from .geometry import (Similarity, axis_rotations24, estimate_normals, manhattan_frame,
                       rotation_angle_deg, umeyama, voxel_downsample)
from .icp import ICPResult, evaluate, icp

FINE_SCHEDULE = (0.4, 0.2, 0.1, 0.05, 0.03)
EVAL_THRESHOLD = 0.05      # m: a splat point "fits" if it is this close to the mesh
COVERAGE_RADIUS = 0.15     # m: mesh area counts as covered if a splat is this close (finds holes)


@dataclass
class AlignmentResult:
    sim: Similarity
    method: str
    fitness: float      # share of splat points within 5 cm of the mesh
    rmse: float         # m, over those points
    coverage: float     # share of mesh samples with a splat within 15 cm
    num_points: int
    notes: list[str]

    @property
    def verdict(self) -> str:
        if self.fitness >= 0.6:
            return "good"
        if self.fitness >= 0.35:
            return "check"
        return "poor"


def splat_alignment_points(g: Gaussians, max_points: int = 50000, min_opacity: float = 0.3,
                           rng: np.random.Generator | None = None) -> np.ndarray:
    """Representative splat centres: opaque, not huge, inside the robust extent, voxel-thinned."""
    rng = rng or np.random.default_rng(0)
    op = g.opacities()
    m = g.finite_mask() & (op >= min_opacity)
    if m.sum() < 2000:
        m = g.finite_mask() & (op >= 0.05)
    big = g.log_scales.max(1)
    m &= big <= np.percentile(big[m], 98)
    pts = g.means[m].astype(np.float64)
    lo, hi = np.percentile(pts, [1, 99], axis=0)
    pad = 0.1 * (hi - lo)
    pts = pts[np.all((pts >= lo - pad) & (pts <= hi + pad), axis=1)]
    pts = voxel_downsample(pts, float(np.linalg.norm(hi - lo)) / 400.0)
    if len(pts) > max_points:
        pts = pts[rng.choice(len(pts), max_points, replace=False)]
    return pts


def _robust_box(p: np.ndarray, frame: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Extent and centre (world coords) of points measured along the frame's axes (2-98%)."""
    q = p @ frame.T
    lo, hi = np.percentile(q, [2, 98], axis=0)
    return hi - lo, frame.T @ ((lo + hi) / 2)


def auto_initial(src: np.ndarray, dst: np.ndarray, dst_normals: np.ndarray, tree: cKDTree,
                 rng: np.random.Generator) -> tuple[ICPResult, list[tuple[float, float]], bool]:
    """Best coarse alignment, a (fitness, scale) summary, and whether a distinct rival fits as well."""
    F_dst, _ = manhattan_frame(dst_normals, rng=rng)
    sub = src if len(src) <= 20000 else src[rng.choice(len(src), 20000, replace=False)]
    n_src, planarity = estimate_normals(sub, k=16)
    F_src, _ = manhattan_frame(n_src, weights=planarity ** 2, rng=rng)

    ext_d, ctr_d = _robust_box(dst, F_dst)
    diag = float(np.linalg.norm(ext_d))
    coarse = src if len(src) <= 6000 else src[rng.choice(len(src), 6000, replace=False)]
    schedule = (diag * 0.08, diag * 0.04, diag * 0.02)

    coarse_results: list[ICPResult] = []
    for P in axis_rotations24():
        R = F_dst.T @ P @ F_src
        rotated = src @ R.T
        ext_s, ctr_s = _robust_box(rotated, F_dst)
        if np.any(ext_s <= 1e-9):
            continue
        s = float(np.exp(np.mean(np.log(ext_d / ext_s))))
        init = Similarity(s, R, ctr_d - s * ctr_s)
        coarse_results.append(icp(coarse, dst, init, schedule, iters=12, tree=tree))
    coarse_results.sort(key=lambda r: -r.fitness)

    # Re-judge the best few at a strict, metric threshold: coarse fitness is lenient.
    finals = []
    for r in coarse_results[:3]:
        fine = icp(coarse, dst, r.sim, (0.4, 0.2, 0.1), iters=15, tree=tree)
        strict, _ = evaluate(coarse, tree, fine.sim, EVAL_THRESHOLD)
        finals.append((strict, fine))
    finals.sort(key=lambda x: -x[0])
    best_strict, best = finals[0]
    rivals = [(f, r) for f, r in finals[1:]
              if rotation_angle_deg(r.sim.R, best.sim.R) > 5.0 and f > 0.9 * best_strict]
    summary = [(f, r.sim.s) for f, r in finals]
    return best, summary, bool(rivals)


def load_point_pairs(path: Path) -> tuple[np.ndarray, np.ndarray, list[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    pairs = data["pairs"] if isinstance(data, dict) else data
    src = np.array([p["splat"] for p in pairs], dtype=np.float64)
    dst = np.array([p["mesh"] for p in pairs], dtype=np.float64)
    labels = [p.get("label", f"pair {i}") for i, p in enumerate(pairs)]
    if len(src) < 3:
        raise ValueError(f"{path}: need at least 3 point pairs, got {len(src)}")
    sv = np.linalg.svd(src - src.mean(0), compute_uv=False)
    if sv[1] < 1e-6 * max(sv[0], 1e-12):
        raise ValueError(f"{path}: the splat points are (nearly) collinear - pick points spread across the room")
    return src, dst, labels


def align(g: Gaussians, mesh_pts: np.ndarray, mesh_normals: np.ndarray, *, points_file: Path | None,
          auto: bool, refine: bool = True, seed: int = 0) -> AlignmentResult:
    rng = np.random.default_rng(seed)
    src = splat_alignment_points(g, rng=rng)
    tree = cKDTree(mesh_pts)
    notes: list[str] = []
    log.info(f"{len(src):,} splat points vs {len(mesh_pts):,} mesh samples")

    if points_file is not None:
        ps, pd, labels = load_point_pairs(points_file)
        init = umeyama(ps, pd)
        res = np.linalg.norm(init.apply(ps) - pd, axis=1)
        for lab, r in zip(labels, res):
            log.info(f"  {lab}: residual {r * 100:.1f} cm")
        log.info(f"manual points: mean residual {res.mean() * 100:.1f} cm over {len(ps)} pairs")
        if res.max() > 0.25:
            notes.append(f"a picked pair is off by {res.max() * 100:.0f} cm - check it was picked on the "
                         "same physical point in both clouds")
        method = "points"
        start = init
        schedule = FINE_SCHEDULE
    elif auto:
        coarse, tried, ambiguous = auto_initial(src, mesh_pts, mesh_normals, tree, rng)
        log.info("best auto candidates (fitness @5 cm, scale): " +
                 ", ".join(f"({f:.2f}, {s:.3f})" for f, s in tried))
        if ambiguous:
            notes.append("two auto candidates fit almost equally well - the room may be symmetric; "
                         "verify the preview or use --points")
        method = "auto"
        start = coarse.sim
        schedule = FINE_SCHEDULE
    else:
        method = "identity"
        start = Similarity.identity()
        schedule = FINE_SCHEDULE

    final = start
    if refine:
        refined = icp(src, mesh_pts, start, schedule, iters=30, tree=tree)
        f0, _ = evaluate(src, tree, start, EVAL_THRESHOLD)
        f1, _ = evaluate(src, tree, refined.sim, EVAL_THRESHOLD)
        if f1 + 1e-6 >= f0:
            final = refined.sim
            method += "+icp"
        elif f0 - f1 > 0.01:
            notes.append(f"ICP made the fit worse ({f0:.2f} -> {f1:.2f}); kept the initial transform")

    fitness, rmse = evaluate(src, tree, final, EVAL_THRESHOLD)
    opaque = np.flatnonzero(g.finite_mask() & (g.opacities() > 0.3))
    if len(opaque) > 300000:
        opaque = rng.choice(opaque, 300000, replace=False)
    moved_tree = cKDTree(final.apply(g.means[opaque]))
    probe = mesh_pts[:: max(1, len(mesh_pts) // 50000)]
    d, _ = moved_tree.query(probe, k=1, distance_upper_bound=COVERAGE_RADIUS, workers=-1)
    coverage = float(np.isfinite(d).mean())
    return AlignmentResult(final, method, fitness, rmse, coverage, len(src), notes)


def write_transform(path: Path, result: AlignmentResult, splat_path: Path, mesh_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "version": 1,
        "from": "splat",
        "to": "world",
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "method": result.method,
        **result.sim.to_json(),
        "metrics": {
            "fitness": round(result.fitness, 4),
            "rmse_m": round(result.rmse, 4),
            "coverage": round(result.coverage, 4),
            "threshold_m": EVAL_THRESHOLD,
            "coverage_radius_m": COVERAGE_RADIUS,
            "points": result.num_points,
            "verdict": result.verdict,
        },
        "notes": result.notes,
        "splat": str(splat_path),
        "mesh": str(mesh_path),
    }
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_transform(path: Path) -> Similarity:
    return Similarity.from_json(json.loads(path.read_text(encoding="utf-8")))


def write_preview(path: Path, mesh_pts: np.ndarray, g: Gaussians, sim: Similarity,
                  rng: np.random.Generator | None = None) -> None:
    """Mesh samples in grey + aligned splat centres in their own colours, for a quick visual check."""
    rng = rng or np.random.default_rng(0)
    mp = mesh_pts if len(mesh_pts) <= 150000 else mesh_pts[rng.choice(len(mesh_pts), 150000, replace=False)]
    keep = np.flatnonzero(g.finite_mask() & (g.opacities() > 0.3))
    if len(keep) > 200000:
        keep = rng.choice(keep, 200000, replace=False)
    sp = sim.apply(g.means[keep])
    cols = np.concatenate([np.full((len(mp), 3), 0.55), g.rgb()[keep]])
    plyio.write_point_cloud(path, np.concatenate([mp, sp]), cols)


def write_picking_files(folder: Path, g: Gaussians, rng: np.random.Generator | None = None) -> Path:
    """Splat centres (splat frame, coloured) + a points.json template for manual picking."""
    rng = rng or np.random.default_rng(0)
    folder.mkdir(parents=True, exist_ok=True)
    keep = np.flatnonzero(g.finite_mask() & (g.opacities() > 0.4))
    if len(keep) > 400000:
        keep = keep[np.argsort(-g.importance()[keep])[:400000]]
    out = folder / "splat_points.ply"
    plyio.write_point_cloud(out, g.means[keep], g.rgb()[keep])
    template = {
        "pairs": [
            {"label": "e.g. kitchen door, top-left corner", "splat": [0, 0, 0], "mesh": [0, 0, 0]},
            {"label": "e.g. window sill, right end", "splat": [0, 0, 0], "mesh": [0, 0, 0]},
            {"label": "e.g. floor corner under the stairs", "splat": [0, 0, 0], "mesh": [0, 0, 0]},
        ]
    }
    (folder / "points.template.json").write_text(json.dumps(template, indent=2), encoding="utf-8")
    return out
