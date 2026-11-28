"""Geometry helpers: similarity transforms, quaternions, Manhattan frames, point clouds."""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import cKDTree


# --------------------------------------------------------------------------- transforms


@dataclass
class Similarity:
    """x' = s * R @ x + t  (uniform scale, proper rotation, translation)."""

    s: float = 1.0
    R: np.ndarray = field(default_factory=lambda: np.eye(3))
    t: np.ndarray = field(default_factory=lambda: np.zeros(3))

    def __post_init__(self) -> None:
        self.s = float(self.s)
        self.R = np.asarray(self.R, dtype=np.float64).reshape(3, 3)
        self.t = np.asarray(self.t, dtype=np.float64).reshape(3)

    @classmethod
    def identity(cls) -> "Similarity":
        return cls()

    def apply(self, pts: np.ndarray) -> np.ndarray:
        return self.s * (np.asarray(pts, dtype=np.float64) @ self.R.T) + self.t

    def matrix(self) -> np.ndarray:
        M = np.eye(4)
        M[:3, :3] = self.s * self.R
        M[:3, 3] = self.t
        return M

    @classmethod
    def from_matrix(cls, M) -> "Similarity":
        M = np.asarray(M, dtype=np.float64)
        A = M[:3, :3]
        det = np.linalg.det(A)
        if det <= 0:
            raise ValueError("matrix is singular or contains a reflection")
        s = det ** (1.0 / 3.0)
        U, _, Vt = np.linalg.svd(A / s)
        return cls(s, U @ Vt, M[:3, 3])

    def inverse(self) -> "Similarity":
        Rt = self.R.T
        return Similarity(1.0 / self.s, Rt, -(Rt @ self.t) / self.s)

    def __matmul__(self, other: "Similarity") -> "Similarity":
        """(a @ b).apply(x) == a.apply(b.apply(x))"""
        return Similarity(self.s * other.s, self.R @ other.R, self.s * (self.R @ other.t) + self.t)

    def to_json(self) -> dict:
        return {
            "matrix": self.matrix().tolist(),
            "scale": self.s,
            "rotation": self.R.tolist(),
            "translation": self.t.tolist(),
        }

    @classmethod
    def from_json(cls, d: dict) -> "Similarity":
        if {"scale", "rotation", "translation"} <= d.keys():
            return cls(d["scale"], d["rotation"], d["translation"])
        return cls.from_matrix(d["matrix"])


def umeyama(src: np.ndarray, dst: np.ndarray, with_scale: bool = True) -> Similarity:
    """Least-squares similarity mapping src -> dst (Umeyama 1991)."""
    src = np.asarray(src, dtype=np.float64)
    dst = np.asarray(dst, dtype=np.float64)
    mu_s, mu_d = src.mean(0), dst.mean(0)
    xs, xd = src - mu_s, dst - mu_d
    cov = xd.T @ xs / len(src)
    U, D, Vt = np.linalg.svd(cov)
    S = np.eye(3)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:
        S[2, 2] = -1.0
    R = U @ S @ Vt
    if with_scale:
        var_s = (xs ** 2).sum() / len(src)
        s = float(np.trace(np.diag(D) @ S) / var_s) if var_s > 0 else 1.0
    else:
        s = 1.0
    return Similarity(s, R, mu_d - s * R @ mu_s)


def rot_x(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float64)


def rot_y(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float64)


def rot_z(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float64)


def random_rotation(rng: np.random.Generator) -> np.ndarray:
    q = rng.normal(size=4)
    return quat_to_rotmat(q / np.linalg.norm(q))


def rotation_angle_deg(Ra: np.ndarray, Rb: np.ndarray) -> float:
    c = (np.trace(Ra.T @ Rb) - 1.0) / 2.0
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


# --------------------------------------------------------------------------- quaternions (w, x, y, z)


def normalize_quats(q: np.ndarray) -> np.ndarray:
    q = np.asarray(q, dtype=np.float64)
    n = np.linalg.norm(q, axis=-1, keepdims=True)
    n[n == 0] = 1.0
    return q / n


def quat_to_rotmat(q: np.ndarray) -> np.ndarray:
    q = normalize_quats(q)
    single = q.ndim == 1
    q = q.reshape(-1, 4)
    w, x, y, z = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    R = np.empty((len(q), 3, 3))
    R[:, 0, 0] = 1 - 2 * (y * y + z * z)
    R[:, 0, 1] = 2 * (x * y - w * z)
    R[:, 0, 2] = 2 * (x * z + w * y)
    R[:, 1, 0] = 2 * (x * y + w * z)
    R[:, 1, 1] = 1 - 2 * (x * x + z * z)
    R[:, 1, 2] = 2 * (y * z - w * x)
    R[:, 2, 0] = 2 * (x * z - w * y)
    R[:, 2, 1] = 2 * (y * z + w * x)
    R[:, 2, 2] = 1 - 2 * (x * x + y * y)
    return R[0] if single else R


def rotmat_to_quat(R: np.ndarray) -> np.ndarray:
    R = np.asarray(R, dtype=np.float64)
    single = R.ndim == 2
    R = R.reshape(-1, 3, 3)
    m00, m11, m22 = R[:, 0, 0], R[:, 1, 1], R[:, 2, 2]
    tr = m00 + m11 + m22
    q = np.empty((len(R), 4))
    case = np.argmax(np.stack([tr, m00, m11, m22], axis=1), axis=1)

    i = case == 0
    s = np.sqrt(np.maximum(tr[i] + 1.0, 1e-12)) * 2
    q[i] = np.stack([0.25 * s, (R[i, 2, 1] - R[i, 1, 2]) / s, (R[i, 0, 2] - R[i, 2, 0]) / s,
                     (R[i, 1, 0] - R[i, 0, 1]) / s], 1)
    i = case == 1
    s = np.sqrt(np.maximum(1.0 + m00[i] - m11[i] - m22[i], 1e-12)) * 2
    q[i] = np.stack([(R[i, 2, 1] - R[i, 1, 2]) / s, 0.25 * s, (R[i, 0, 1] + R[i, 1, 0]) / s,
                     (R[i, 0, 2] + R[i, 2, 0]) / s], 1)
    i = case == 2
    s = np.sqrt(np.maximum(1.0 + m11[i] - m00[i] - m22[i], 1e-12)) * 2
    q[i] = np.stack([(R[i, 0, 2] - R[i, 2, 0]) / s, (R[i, 0, 1] + R[i, 1, 0]) / s, 0.25 * s,
                     (R[i, 1, 2] + R[i, 2, 1]) / s], 1)
    i = case == 3
    s = np.sqrt(np.maximum(1.0 + m22[i] - m00[i] - m11[i], 1e-12)) * 2
    q[i] = np.stack([(R[i, 1, 0] - R[i, 0, 1]) / s, (R[i, 0, 2] + R[i, 2, 0]) / s,
                     (R[i, 1, 2] + R[i, 2, 1]) / s, 0.25 * s], 1)

    q[q[:, 0] < 0] *= -1
    q = normalize_quats(q)
    return q[0] if single else q


def quat_mul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Hamilton product; rotmat(a*b) == rotmat(a) @ rotmat(b)."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    aw, ax, ay, az = np.moveaxis(a, -1, 0)
    bw, bx, by, bz = np.moveaxis(b, -1, 0)
    return np.stack([
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    ], axis=-1)


# --------------------------------------------------------------------------- point clouds


def voxel_downsample(points: np.ndarray, voxel: float) -> np.ndarray:
    """Average all points falling in the same voxel."""
    if voxel <= 0 or len(points) == 0:
        return points
    keys = np.floor(points / voxel).astype(np.int64)
    _, inv, counts = np.unique(keys, axis=0, return_inverse=True, return_counts=True)
    inv = inv.reshape(-1)
    out = np.zeros((len(counts), 3))
    for d in range(3):
        out[:, d] = np.bincount(inv, weights=points[:, d], minlength=len(counts))
    return out / counts[:, None]


def estimate_normals(points: np.ndarray, k: int = 16) -> tuple[np.ndarray, np.ndarray]:
    """PCA normals and a planarity score in [0, 1] per point."""
    k = min(k, len(points))
    tree = cKDTree(points)
    _, idx = tree.query(points, k=k, workers=-1)
    nb = points[idx]
    centered = nb - nb.mean(axis=1, keepdims=True)
    cov = np.einsum("nki,nkj->nij", centered, centered) / k
    evals, evecs = np.linalg.eigh(cov)
    normals = evecs[:, :, 0]
    planarity = (evals[:, 1] - evals[:, 0]) / (evals[:, 2] + 1e-12)
    return normals, np.clip(planarity, 0.0, 1.0)


def fibonacci_sphere(n: int) -> np.ndarray:
    i = np.arange(n) + 0.5
    phi = np.arccos(1.0 - 2.0 * i / n)
    theta = math.pi * (1.0 + 5 ** 0.5) * i
    return np.stack([np.cos(theta) * np.sin(phi), np.sin(theta) * np.sin(phi), np.cos(phi)], axis=1)


def _axis_score(normals: np.ndarray, weights: np.ndarray, cands: np.ndarray, cos_t: float) -> np.ndarray:
    scores = np.empty(len(cands))
    for i in range(0, len(cands), 256):
        dots = np.abs(normals @ cands[i:i + 256].T)
        scores[i:i + 256] = weights @ (dots > cos_t)
    return scores


def _refine_axis(normals, weights, d, cos_t, iters=4):
    for _ in range(iters):
        dots = normals @ d
        m = np.abs(dots) > cos_t
        if not m.any():
            break
        v = (weights[m] * np.sign(dots[m]))[:, None] * normals[m]
        v = v.sum(0)
        nv = np.linalg.norm(v)
        if nv == 0:
            break
        d = v / nv
    return d


def manhattan_frame(normals: np.ndarray, weights: np.ndarray | None = None, angle_deg: float = 8.0,
                    max_samples: int = 30000, rng: np.random.Generator | None = None
                    ) -> tuple[np.ndarray, np.ndarray]:
    """Three dominant orthogonal surface directions (rows of a rotation matrix) and their support."""
    rng = rng or np.random.default_rng(0)
    normals = np.asarray(normals, dtype=np.float64)
    nn = np.linalg.norm(normals, axis=1)
    good = nn > 1e-9
    normals = normals[good] / nn[good, None]
    w = np.ones(len(normals)) if weights is None else np.asarray(weights, dtype=np.float64)[good]
    if len(normals) > max_samples:
        p = w / w.sum()
        idx = rng.choice(len(normals), size=max_samples, replace=True, p=p)
        normals, w = normals[idx], np.ones(max_samples)
    w = w / w.sum()
    cos_t = math.cos(math.radians(angle_deg))

    cands = fibonacci_sphere(6000)
    cands = cands[cands[:, 2] >= 0]
    s1 = _axis_score(normals, w, cands, cos_t)
    d1 = _refine_axis(normals, w, cands[int(np.argmax(s1))], cos_t)

    u = np.cross(d1, [1.0, 0.0, 0.0])
    if np.linalg.norm(u) < 0.1:
        u = np.cross(d1, [0.0, 1.0, 0.0])
    u /= np.linalg.norm(u)
    v = np.cross(d1, u)
    phis = np.radians(np.arange(0.0, 180.0, 0.25))
    circle = np.cos(phis)[:, None] * u + np.sin(phis)[:, None] * v
    s2 = _axis_score(normals, w, circle, cos_t)
    d2 = _refine_axis(normals, w, circle[int(np.argmax(s2))], cos_t)
    d2 = d2 - (d2 @ d1) * d1
    d2 /= np.linalg.norm(d2)
    d3 = np.cross(d1, d2)

    F = np.stack([d1, d2, d3])
    support = _axis_score(normals, w, F, cos_t)
    return F, support


def axis_rotations24() -> list[np.ndarray]:
    """All 24 proper rotations that map coordinate axes onto (signed) coordinate axes."""
    mats = []
    for perm in itertools.permutations(range(3)):
        for signs in itertools.product((1.0, -1.0), repeat=3):
            M = np.zeros((3, 3))
            M[np.arange(3), perm] = signs
            if np.linalg.det(M) > 0:
                mats.append(M)
    return mats


def statistical_inliers(points: np.ndarray, k: int = 12, std_ratio: float = 3.0) -> np.ndarray:
    """Boolean mask of points whose mean k-NN distance is within mean + std_ratio * std."""
    if len(points) <= k + 1:
        return np.ones(len(points), dtype=bool)
    tree = cKDTree(points)
    d, _ = tree.query(points, k=k + 1, workers=-1)
    md = d[:, 1:].mean(1)
    return md <= md.mean() + std_ratio * md.std()
