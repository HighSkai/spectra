"""Trimmed, scale-aware point-to-point ICP (splat centres -> mesh surface samples)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .geometry import Similarity, umeyama


@dataclass
class ICPResult:
    sim: Similarity
    fitness: float      # fraction of source points within `threshold` of the target
    rmse: float         # RMS distance of those inliers
    threshold: float
    iterations: int


def evaluate(src: np.ndarray, tree: cKDTree, sim: Similarity, threshold: float) -> tuple[float, float]:
    d, _ = tree.query(sim.apply(src), k=1, distance_upper_bound=threshold, workers=-1)
    m = np.isfinite(d)
    if not m.any():
        return 0.0, float("inf")
    return float(m.mean()), float(np.sqrt(np.mean(d[m] ** 2)))


def icp(src: np.ndarray, dst: np.ndarray, init: Similarity, schedule: tuple[float, ...],
        iters: int = 20, with_scale: bool = True, tree: cKDTree | None = None,
        min_pairs: int = 30) -> ICPResult:
    """Refine `init` so that init.apply(src) lies on dst.

    `schedule` is a list of shrinking correspondence distances; pairs farther apart
    than the current distance are ignored (handles partial overlap and floaters).
    """
    tree = tree if tree is not None else cKDTree(dst)
    sim = init
    total = 0
    probe = src[:: max(1, len(src) // 2000)]
    for thr in schedule:
        for _ in range(iters):
            moved = sim.apply(src)
            d, j = tree.query(moved, k=1, distance_upper_bound=thr, workers=-1)
            m = np.isfinite(d)
            if m.sum() < min_pairs:
                break
            new = umeyama(src[m], dst[j[m]], with_scale=with_scale)
            shift = np.mean(np.linalg.norm(new.apply(probe) - sim.apply(probe), axis=1))
            sim = new
            total += 1
            if shift < thr * 1e-3:
                break
    fitness, rmse = evaluate(src, tree, sim, schedule[-1])
    return ICPResult(sim, fitness, rmse, schedule[-1], total)
