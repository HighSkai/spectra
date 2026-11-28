"""Real spherical harmonics in the 3D Gaussian Splatting convention, plus SH rotation.

When a splat scene is rotated, the view-dependent colour stored in the SH
coefficients must be rotated too, otherwise reflections and sheen point the
wrong way. Each SH band l transforms with a (2l+1)x(2l+1) orthogonal matrix
D_l satisfying Y_l(R d) = D_l Y_l(d); the new coefficients are c' = D_l c.
D_l is solved numerically from sample directions, which is exact up to float
precision and avoids hand-coding Wigner matrices.
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

C0 = 0.28209479177387814
C1 = 0.4886025119029199
C2 = (1.0925484305920792, -1.0925484305920792, 0.31539156525252005,
      -1.0925484305920792, 0.5462742152960396)
C3 = (-0.5900435899266435, 2.890611442640554, -0.4570457994644658,
      0.3731763325901154, -0.4570457994644658, 1.445305721320277,
      -0.5900435899266435)


def num_coeffs(degree: int) -> int:
    return (degree + 1) ** 2


def degree_from_rest(rest_per_channel: int) -> int:
    """SH degree from the number of non-DC coefficients per colour channel."""
    k = rest_per_channel + 1
    d = math.isqrt(k) - 1
    if (d + 1) ** 2 != k:
        raise ValueError(f"{rest_per_channel} extra SH coefficients per channel is not a valid SH layout")
    return d


def sh_basis(dirs: np.ndarray, degree: int) -> np.ndarray:
    """Evaluate the real SH basis (3DGS sign convention) for unit directions -> (M, (degree+1)^2)."""
    dirs = np.asarray(dirs, dtype=np.float64)
    x, y, z = dirs[:, 0], dirs[:, 1], dirs[:, 2]
    cols = [np.full_like(x, C0)]
    if degree >= 1:
        cols += [-C1 * y, C1 * z, -C1 * x]
    if degree >= 2:
        xx, yy, zz = x * x, y * y, z * z
        xy, yz, xz = x * y, y * z, x * z
        cols += [C2[0] * xy, C2[1] * yz, C2[2] * (2 * zz - xx - yy), C2[3] * xz, C2[4] * (xx - yy)]
    if degree >= 3:
        cols += [
            C3[0] * y * (3 * xx - yy),
            C3[1] * xy * z,
            C3[2] * y * (4 * zz - xx - yy),
            C3[3] * z * (2 * zz - 3 * xx - 3 * yy),
            C3[4] * x * (4 * zz - xx - yy),
            C3[5] * z * (xx - yy),
            C3[6] * x * (xx - 3 * yy),
        ]
    if degree > 3:
        raise ValueError("SH degree > 3 is not supported")
    return np.stack(cols, axis=-1)


def eval_sh_color(sh0: np.ndarray, shN: np.ndarray, dirs: np.ndarray) -> np.ndarray:
    """RGB as a 3DGS renderer computes it (before clamping): 0.5 + sum_k c_k Y_k(d)."""
    degree = degree_from_rest(shN.shape[1])
    basis = sh_basis(dirs, degree)
    coeffs = np.concatenate([sh0[:, None, :], shN], axis=1).astype(np.float64)
    return np.einsum("nk,nkc->nc", basis, coeffs) + 0.5


@lru_cache(maxsize=1)
def _sample_dirs() -> np.ndarray:
    n = 96
    i = np.arange(n) + 0.5
    phi = np.arccos(1.0 - 2.0 * i / n)
    theta = math.pi * (1.0 + 5 ** 0.5) * i
    return np.stack([np.cos(theta) * np.sin(phi), np.sin(theta) * np.sin(phi), np.cos(phi)], axis=1)


def band_rotation(R: np.ndarray, band: int) -> np.ndarray:
    """Matrix D with Y_band(R d) = D @ Y_band(d) for every unit direction d."""
    dirs = _sample_dirs()
    lo, hi = band * band, (band + 1) ** 2
    A = sh_basis(dirs, band)[:, lo:hi]                     # (M, 2l+1): rows are Y(d)^T
    B = sh_basis(dirs @ np.asarray(R, float).T, band)[:, lo:hi]  # rows are Y(R d)^T
    Dt, *_ = np.linalg.lstsq(A, B, rcond=None)              # A @ D^T = B
    return Dt.T


def rotate_sh(shN: np.ndarray, R: np.ndarray) -> np.ndarray:
    """Rotate non-DC SH coefficients (N, K, 3) for a scene rotated by proper rotation R."""
    if shN.shape[1] == 0:
        return shN.copy()
    if np.linalg.det(R) < 0:
        raise ValueError("SH rotation needs a proper rotation (det = +1)")
    degree = degree_from_rest(shN.shape[1])
    out = np.empty_like(shN)
    src = shN.astype(np.float64)
    for band in range(1, degree + 1):
        D = band_rotation(R, band)
        s, e = band * band - 1, (band + 1) ** 2 - 1
        out[:, s:e, :] = np.einsum("ij,njc->nic", D, src[:, s:e, :])
    return out
