"""3D Gaussian splat container with PLY I/O, similarity transforms and pruning."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import plyio
from .geometry import Similarity, normalize_quats, quat_mul, quat_to_rotmat, rotmat_to_quat
from .sh import C0, degree_from_rest, rotate_sh


def sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.asarray(x, dtype=np.float64)))


def logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(np.asarray(p, dtype=np.float64), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


@dataclass
class Gaussians:
    """Splat parameters in the standard 3DGS storage convention.

    means (N,3); log_scales (N,3) natural log; quats (N,4) as w,x,y,z;
    opacity_logits (N,); sh0 (N,3) DC term; shN (N,K,3) higher bands,
    coefficient-major with colour as the last axis.
    """

    means: np.ndarray
    log_scales: np.ndarray
    quats: np.ndarray
    opacity_logits: np.ndarray
    sh0: np.ndarray
    shN: np.ndarray

    def __post_init__(self) -> None:
        self.means = np.ascontiguousarray(self.means, dtype=np.float32)
        self.log_scales = np.ascontiguousarray(self.log_scales, dtype=np.float32)
        self.quats = np.ascontiguousarray(self.quats, dtype=np.float32)
        self.opacity_logits = np.ascontiguousarray(self.opacity_logits, dtype=np.float32).reshape(-1)
        self.sh0 = np.ascontiguousarray(self.sh0, dtype=np.float32)
        self.shN = np.ascontiguousarray(self.shN, dtype=np.float32)
        n = len(self.means)
        if self.shN.ndim != 3:
            self.shN = self.shN.reshape(n, -1, 3)
        for name, arr, shape in [("log_scales", self.log_scales, (n, 3)), ("quats", self.quats, (n, 4)),
                                 ("opacity_logits", self.opacity_logits, (n,)), ("sh0", self.sh0, (n, 3))]:
            if arr.shape != shape:
                raise ValueError(f"{name} has shape {arr.shape}, expected {shape}")
        degree_from_rest(self.shN.shape[1])

    # ------------------------------------------------------------------ basics
    def __len__(self) -> int:
        return len(self.means)

    @property
    def sh_degree(self) -> int:
        return degree_from_rest(self.shN.shape[1])

    def opacities(self) -> np.ndarray:
        return sigmoid(self.opacity_logits)

    def scales(self) -> np.ndarray:
        return np.exp(self.log_scales.astype(np.float64))

    def rgb(self) -> np.ndarray:
        """View-independent base colour in [0, 1]."""
        return np.clip(0.5 + C0 * self.sh0.astype(np.float64), 0.0, 1.0)

    def subset(self, idx) -> "Gaussians":
        return Gaussians(self.means[idx], self.log_scales[idx], self.quats[idx],
                         self.opacity_logits[idx], self.sh0[idx], self.shN[idx])

    def with_sh_degree(self, degree: int) -> "Gaussians":
        degree = max(0, min(degree, self.sh_degree))
        k = (degree + 1) ** 2 - 1
        return Gaussians(self.means, self.log_scales, self.quats, self.opacity_logits, self.sh0, self.shN[:, :k])

    def finite_mask(self) -> np.ndarray:
        m = np.isfinite(self.means).all(1) & np.isfinite(self.log_scales).all(1)
        m &= np.isfinite(self.quats).all(1) & (np.linalg.norm(self.quats, axis=1) > 1e-8)
        m &= np.isfinite(self.opacity_logits) & np.isfinite(self.sh0).all(1)
        if self.shN.shape[1]:
            m &= np.isfinite(self.shN).all((1, 2))
        return m

    def importance(self) -> np.ndarray:
        """Rough visual weight: opacity x projected footprint (area of the two largest axes)."""
        s = np.sort(self.log_scales.astype(np.float64), axis=1)
        return self.opacities() * np.exp(s[:, 1] + s[:, 2])

    def normals(self) -> np.ndarray:
        """Axis of the smallest scale for each splat (surface normal for flat splats)."""
        R = quat_to_rotmat(self.quats)
        axis = np.argmin(self.log_scales, axis=1)
        return R[np.arange(len(self)), :, axis]

    def covariances(self) -> np.ndarray:
        R = quat_to_rotmat(self.quats)
        s2 = self.scales() ** 2
        return np.einsum("nij,nj,nkj->nik", R, s2, R)

    # ------------------------------------------------------------------ transforms
    def transformed(self, sim: Similarity) -> "Gaussians":
        """Apply x' = s R x + t to every splat, including orientation and SH colour."""
        R = sim.R
        means = sim.apply(self.means)
        log_scales = self.log_scales.astype(np.float64) + np.log(sim.s)
        qR = rotmat_to_quat(R)
        quats = quat_mul(np.broadcast_to(qR, (len(self), 4)), normalize_quats(self.quats))
        shN = rotate_sh(self.shN, R)
        return Gaussians(means, log_scales, quats, self.opacity_logits, self.sh0, shN)

    @staticmethod
    def concat(items: list["Gaussians"]) -> "Gaussians":
        degree = min(g.sh_degree for g in items)
        items = [g.with_sh_degree(degree) for g in items]
        return Gaussians(*(np.concatenate([getattr(g, f) for g in items]) for f in
                           ("means", "log_scales", "quats", "opacity_logits", "sh0", "shN")))


# ---------------------------------------------------------------------- PLY I/O


def load_gaussians(path: str | Path) -> Gaussians:
    v = plyio.read_ply(path)
    if "vertex" not in v:
        raise ValueError(f"{path}: no vertex element")
    v = v["vertex"]
    names = set(v.dtype.names)
    need = {"x", "y", "z", "f_dc_0", "f_dc_1", "f_dc_2", "scale_0", "scale_1", "scale_2",
            "rot_0", "rot_1", "rot_2", "rot_3"}
    missing = need - names
    if missing:
        if {"packed_position", "packed_rotation"} & names or "chunk" in names:
            raise ValueError(f"{path} is a compressed PLY; decompress it first "
                             "(splat-transform in.compressed.ply out.ply)")
        raise ValueError(f"{path} is not a 3DGS PLY (missing {sorted(missing)})")
    n = len(v)
    if "opacity" in names:
        op = v["opacity"]
    elif "opacity_linear" in names:
        op = logit(v["opacity_linear"])
    else:
        raise ValueError(f"{path}: no opacity property")
    rest = sorted((p for p in names if p.startswith("f_rest_")), key=lambda p: int(p[7:]))
    if len(rest) % 3:
        raise ValueError(f"{path}: f_rest count {len(rest)} is not divisible by 3")
    k = len(rest) // 3
    if k:
        flat = np.stack([v[p] for p in rest], axis=1)            # channel-major (INRIA convention)
        shN = flat.reshape(n, 3, k).transpose(0, 2, 1)
    else:
        shN = np.zeros((n, 0, 3), dtype=np.float32)
    return Gaussians(
        means=np.stack([v["x"], v["y"], v["z"]], 1),
        log_scales=np.stack([v["scale_0"], v["scale_1"], v["scale_2"]], 1),
        quats=np.stack([v["rot_0"], v["rot_1"], v["rot_2"], v["rot_3"]], 1),
        opacity_logits=op,
        sh0=np.stack([v["f_dc_0"], v["f_dc_1"], v["f_dc_2"]], 1),
        shN=shN,
    )


def save_gaussians(path: str | Path, g: Gaussians, comments: list[str] | None = None) -> None:
    """Write a standard 3DGS PLY (same property order as gsplat's exporter)."""
    cols: dict[str, np.ndarray] = {}
    for i, a in enumerate("xyz"):
        cols[a] = g.means[:, i]
    for i in range(3):
        cols[f"f_dc_{i}"] = g.sh0[:, i]
    k = g.shN.shape[1]
    if k:
        flat = g.shN.transpose(0, 2, 1).reshape(len(g), 3 * k)
        for j in range(3 * k):
            cols[f"f_rest_{j}"] = flat[:, j]
    cols["opacity"] = g.opacity_logits
    for i in range(3):
        cols[f"scale_{i}"] = g.log_scales[:, i]
    for i in range(4):
        cols[f"rot_{i}"] = g.quats[:, i]
    cols = {k_: np.ascontiguousarray(v_, dtype=np.float32) for k_, v_ in cols.items()}
    plyio.write_ply(path, {"vertex": plyio.structured(cols)}, comments=comments)
