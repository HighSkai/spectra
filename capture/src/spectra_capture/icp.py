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


def _rodrigues(w: np.ndarray) -> np.ndarray:
    th = float(np.linalg.norm(w))
    if th < 1e-12:
        return np.eye(3)
    k = w / th
    Kx = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + np.sin(th) * Kx + (1 - np.cos(th)) * Kx @ Kx


def plane_residuals(src: np.ndarray, dst: np.ndarray, dst_normals: np.ndarray, tree: cKDTree,
                    sim: Similarity, radius: float) -> np.ndarray:
    """Signed point-to-plane distances (NaN where no surface sample is within `radius`)."""
    p = sim.apply(src)
    d, j = tree.query(p, k=1, distance_upper_bound=radius, workers=-1)
    out = np.full(len(p), np.nan)
    m = np.isfinite(d)
    out[m] = np.einsum("ij,ij->i", p[m] - dst[j[m]], dst_normals[j[m]])
    return out


def icp_point_to_plane(src: np.ndarray, dst: np.ndarray, dst_normals: np.ndarray, init: Similarity,
                       schedule: tuple[float, ...] = (0.1, 0.05, 0.03, 0.02), iters: int = 15,
                       tree: cKDTree | None = None) -> Similarity:
    """Rigid refinement that minimises distance to the surface, not to the nearest sample.

    Point-to-point ICP is biased by how densely the mesh was sampled (a perfect point between
    samples still looks centimetres off); point-to-plane converges onto the surface itself.
    The scale of `init` is kept.
    """
    tree = tree if tree is not None else cKDTree(dst)
    sim = init
    for thr in schedule:
        for _ in range(iters):
            p = sim.apply(src)
            d, j = tree.query(p, k=1, distance_upper_bound=thr * 2, workers=-1)
            m = np.isfinite(d)
            if m.sum() < 30:
                break
            pm, q, n = p[m], dst[j[m]], dst_normals[j[m]]
            r = np.einsum("ij,ij->i", pm - q, n)
            keep = np.abs(r) < thr
            if keep.sum() < 30:
                break
            pm, n, r = pm[keep], n[keep], r[keep]
            c = pm.mean(0)
            A = np.hstack([np.cross(pm - c, n), n])
            w = 1.0 / np.maximum(np.abs(r), thr * 0.05)  # Huber-like: far points count less
            x, *_ = np.linalg.lstsq(A * w[:, None], -r * w, rcond=None)
            dR = _rodrigues(x[:3])
            sim = Similarity(1.0, dR, c - dR @ c + x[3:]) @ sim
            if np.linalg.norm(x[:3]) < 1e-7 and np.linalg.norm(x[3:]) < 1e-6:
                break
    return sim
