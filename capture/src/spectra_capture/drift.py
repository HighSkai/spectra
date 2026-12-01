"""Correcting the phone's tracking drift before the mesh is built.

ARKit's poses are good from moment to moment, but they drift: when the phone comes back to a wall
it saw half a minute earlier, it may place it several centimetres away from where it was (on real
scans: frames under 3 s apart agree on depth to about 1 cm, frames 10-30 s apart by 3-10 cm).
Fusing both passes then gives that wall twice, a few centimetres apart.

What can drift is what the phone can't measure directly: its position and its heading (the turn
about the vertical). Its tilt can't, because ARKit keeps the world frame aligned with gravity using
the accelerometer. So the correction per keyframe is a shift d and a heading turn about the camera,
nothing else; letting tilt vary too fits depth noise, and the photos then disagree with each other
(on one real scan, 2 degrees of invented tilt made the splat training collapse).

All keyframes are solved at once, as a pose graph would:

* Each keyframe's LiDAR points are matched to points of keyframes a few seconds older or more,
  point-to-plane: a match says "at these two moments the same surface was this far apart, along
  its normal". A flat wall constrains only its own normal; the other directions are left to the
  other terms.
* Neighbouring keyframes move together (drift changes slowly).
* The scan's start is the reference (no correction), and a weak pull towards no correction keeps
  directions nothing constrains where ARKit put them.

The matches are refound and the system re-solved a few times (Gauss-Newton, robust weights).
"""

from __future__ import annotations

import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import lsqr
from scipy.spatial import cKDTree

from . import log

LEVER = 2.0  # m: heading turns are solved as (turn x LEVER), so shifts and turns are on a similar scale
UP = np.array([0.0, 1.0, 0.0])  # ARKit's world up (+Y, gravity-aligned)


def _rot(w: np.ndarray) -> np.ndarray:
    """Rotation matrices for rotation vectors (..., 3)."""
    w = np.asarray(w, dtype=np.float64)
    th = np.linalg.norm(w, axis=-1, keepdims=True)
    k = np.where(th > 1e-12, w / np.maximum(th, 1e-12), 0.0)
    K = np.zeros(w.shape[:-1] + (3, 3))
    K[..., 0, 1], K[..., 0, 2], K[..., 1, 2] = -k[..., 2], k[..., 1], -k[..., 0]
    K[..., 1, 0], K[..., 2, 0], K[..., 2, 1] = k[..., 2], -k[..., 1], k[..., 0]
    s, c = np.sin(th)[..., None], np.cos(th)[..., None]
    return np.eye(3) + s * K + (1 - c) * (K @ K)


def depth_points(depth: np.ndarray, intrinsics, c2w: np.ndarray, stride: int = 4, max_depth: float = 6.0
                 ) -> tuple[np.ndarray, np.ndarray]:
    """World points with normals (from the depth map's neighbours), for one frame."""
    fx, fy, cx, cy = intrinsics
    h, w = depth.shape
    stride = stride if w >= 128 else 1
    v, u = np.mgrid[0:h - stride:stride, 0:w - stride:stride]
    z = depth[v, u]
    zr, zd = depth[v, u + stride], depth[v + stride, u]
    ok = ((z > 0) & (z <= max_depth) & (zr > 0) & (zd > 0)
          & (np.abs(zr - z) < 0.05 * z) & (np.abs(zd - z) < 0.05 * z))
    if not ok.any():
        return np.zeros((0, 3)), np.zeros((0, 3))
    u, v, z, zr, zd = u[ok], v[ok], z[ok], zr[ok], zd[ok]

    def back(uu, vv, zz):
        return np.stack([(uu - cx) / fx * zz, (vv - cy) / fy * zz, zz], 1)

    p = back(u, v, z)
    n = np.cross(back(u + stride, v, zr) - p, back(u, v + stride, zd) - p)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    n *= -np.sign(np.einsum("ij,ij->i", n, p))[:, None]  # facing the camera
    R, t = c2w[:3, :3], c2w[:3, 3]
    return p @ R.T + t, n @ R.T


def _apply(pts, nrm, kf, centres, x, up):
    """Points and normals moved by each keyframe's current correction (shift + heading turn about the camera)."""
    R = _rot(np.outer(x[:, 3] / LEVER, up) if up is not None else np.zeros((len(x), 3)))[kf]
    c = centres[kf]
    p = c + x[kf, :3] + np.einsum("nij,nj->ni", R, pts - c)
    n = np.einsum("nij,nj->ni", R, nrm)
    return p, n


def _matches(moved, mnrm, kf, min_age: int, thr: float, per_frame: int, rng):
    """Point-to-plane matches from each keyframe's points to points of keyframes >= min_age older."""
    tree = cKDTree(moved)
    out_a, out_b = [], []
    order = np.argsort(kf, kind="stable")
    starts = np.searchsorted(kf[order], np.arange(kf.max() + 2))
    for k in range(min_age, kf.max() + 1):
        mine = order[starts[k]:starts[k + 1]]
        if len(mine) == 0:
            continue
        if len(mine) > per_frame:
            mine = rng.choice(mine, per_frame, replace=False)
        d, j = tree.query(moved[mine], k=12, distance_upper_bound=thr * 2, workers=-1)
        jj = np.where(np.isfinite(d), j, 0)
        old = np.isfinite(d) & (kf[jj] <= k - min_age)
        first = np.argmax(old, axis=1)
        has = old[np.arange(len(mine)), first]
        if not has.any():
            continue
        a, b = mine[has], jj[np.arange(len(mine)), first][has]
        good = np.einsum("ij,ij->i", mnrm[a], mnrm[b]) > 0.8                     # same surface, same side
        good &= np.abs(np.einsum("ij,ij->i", moved[a] - moved[b], mnrm[b])) < thr
        out_a.append(a[good])
        out_b.append(b[good])
    if not out_a:
        return None
    return np.concatenate(out_a), np.concatenate(out_b)


def correct_drift(views, count: int, *, max_keyframes: int = 400, min_age: int | None = None,
                  smooth: float = 2.0, per_frame: int = 300, rounds=(0.15, 0.10, 0.07, 0.05, 0.04, 0.03, 0.03),
                  up: np.ndarray | None = UP, seed: int = 0) -> tuple[list[np.ndarray], dict]:
    """Corrections for frames 0..count-1 (in time order), as 4x4 transforms M: corrected c2w = M @ c2w.

    `views(i)` returns (depth in metres, (fx, fy, cx, cy) of the depth map, c2w with OpenCV axes) or None.
    `up` is the world's up direction (heading turns are about it); None corrects position only.
    """
    up = None if up is None else np.asarray(up, dtype=np.float64) / np.linalg.norm(up)
    gap = max(1, int(np.ceil(count / max_keyframes)))
    keys = list(range(0, count, gap))
    K = len(keys)
    if min_age is None:
        min_age = min(16, max(4, K // 8))   # about 2 s of a 60 fps scan
    pts, nrm, kf = [], [], []
    centres = np.zeros((K, 3))
    shown = -1
    for n, i in enumerate(keys):
        pct = int(50 * (n + 1) / K)
        if pct >= shown + 5:
            print(f"    correcting drift {pct:3d}%|", flush=True)  # read by the app's progress bar
            shown = pct
        v = views(i)
        if v is None:
            continue
        centres[n] = v[2][:3, 3]
        p, nn = depth_points(*v)
        if len(p) > 600:
            sel = np.linspace(0, len(p) - 1, 600).astype(int)
            p, nn = p[sel], nn[sel]
        pts.append(p)
        nrm.append(nn)
        kf.append(np.full(len(p), n))
    identity = [np.eye(4) for _ in range(count)]
    if not pts or K <= min_age:
        return identity, {"keyframes": K, "matches": 0, "max_correction_m": 0.0, "max_turn_deg": 0.0}
    pts, nrm, kf = np.concatenate(pts), np.concatenate(nrm), np.concatenate(kf)
    dof = 4 if up is not None else 3

    # fixed rows: smoothness between neighbouring keyframes, a weak pull to no correction, the start fixed
    ar = np.arange(K - 1)
    S = sp.vstack([sp.csr_matrix((np.r_[-np.ones(K - 1), np.ones(K - 1)] * smooth,
                                  (np.r_[ar, ar], np.r_[dof * ar + c, dof * (ar + 1) + c])), shape=(K - 1, dof * K))
                   for c in range(dof)]).tocsr()
    P = sp.identity(dof * K, format="csr") * 0.05
    Z = sp.csr_matrix((np.full(dof, 1000.0), (np.arange(dof), np.arange(dof))), shape=(dof, dof * K))
    fixed = sp.vstack([S, P, Z]).tocsr()

    rng = np.random.default_rng(seed)
    x = np.zeros((K, 4))  # shift (m) and heading turn x LEVER
    used = 0
    for r_i, thr in enumerate(rounds):
        moved, mnrm = _apply(pts, nrm, kf, centres, x, up)
        m = _matches(moved, mnrm, kf, min_age, thr, per_frame, rng)
        print(f"    correcting drift {50 + int(50 * (r_i + 1) / len(rounds)):3d}%|", flush=True)
        if m is None or len(m[0]) < 100:
            break
        a, b = m
        used = len(a)
        i, j = kf[a], kf[b]
        n = mnrm[b]
        r = np.einsum("ij,ij->i", moved[a] - moved[b], n)
        w = 1.0 / np.maximum(np.abs(r), 0.004)  # robust: matches that still disagree a lot count less
        w = np.sqrt(w / w.mean())
        blocks = [n, -n]
        cols = [dof * i[:, None] + np.arange(3), dof * j[:, None] + np.arange(3)]
        if up is not None:
            ci, cj = centres[i] + x[i, :3], centres[j] + x[j, :3]
            blocks += [(np.cross(moved[a] - ci, n) @ up / LEVER)[:, None], -(np.cross(moved[b] - cj, n) @ up / LEVER)[:, None]]
            cols += [(dof * i + 3)[:, None], (dof * j + 3)[:, None]]
        vals = np.concatenate(blocks, 1) * w[:, None]
        cc = np.concatenate(cols, 1)
        e = np.repeat(np.arange(len(a)), cc.shape[1])
        A = sp.vstack([sp.csr_matrix((vals.ravel(), (e, cc.ravel())), shape=(len(a), dof * K)), fixed]).tocsr()
        xc = x[:, :dof].ravel()
        b_vec = np.r_[-r * w, -(fixed @ xc)]
        delta = lsqr(A, b_vec, atol=1e-10, btol=1e-10, iter_lim=10000)[0].reshape(K, dof)
        x[:, :dof] += delta

    kx = np.array(keys, dtype=float)
    out = []
    for f in range(count):
        xi = np.array([np.interp(f, kx, x[:, c]) for c in range(4)])
        k = min(int(np.searchsorted(kx, f, side="right")) - 1, K - 1)
        c = centres[k]
        R = _rot(up * xi[3] / LEVER) if up is not None else np.eye(3)
        M = np.eye(4)
        M[:3, :3] = R
        M[:3, 3] = c + xi[:3] - R @ c   # turn about the camera, then shift
        out.append(M)
    shift = np.linalg.norm(x[:, :3], axis=1)
    turn = np.degrees(np.abs(x[:, 3]) / LEVER)
    stats = {"keyframes": K, "matches": int(used), "min_age_keyframes": min_age,
             "max_correction_m": round(float(shift.max()), 4), "median_correction_m": round(float(np.median(shift)), 4),
             "max_turn_deg": round(float(turn.max()), 2)}
    if used:
        # How far apart the passes are along the matched surfaces, before and after (the same surface pairs,
        # matched again at a generous distance so that "before" isn't limited by the final tight threshold)
        moved, mnrm = _apply(pts, nrm, kf, centres, x, up)
        m = _matches(moved, mnrm, kf, min_age, 0.05, per_frame, np.random.default_rng(seed + 1))
        if m is not None and len(m[0]) >= 100:
            a, b = m
            after = np.abs(np.einsum("ij,ij->i", moved[a] - moved[b], mnrm[b]))
            raw, rnrm = _apply(pts, nrm, kf, centres, np.zeros_like(x), up)
            before = np.abs(np.einsum("ij,ij->i", raw[a] - raw[b], rnrm[b]))
            stats["passes_before_mm"] = round(float(np.median(before)) * 1000, 1)
            stats["passes_after_mm"] = round(float(np.median(after)) * 1000, 1)
    log.info(f"drift over the scan: up to {stats['max_correction_m'] * 100:.1f} cm and {stats['max_turn_deg']:.1f} deg "
             f"of heading (median {stats['median_correction_m'] * 100:.1f} cm), from {used:,} matches between passes")
    if "passes_after_mm" in stats:
        log.info(f"matched surfaces on different passes agree to {stats['passes_after_mm']:.1f} mm "
                 f"(median; {stats['passes_before_mm']:.1f} mm before correcting)")
    return out, stats
