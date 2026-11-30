"""A LiDAR mesh from depth maps, for captures that don't come with one (Stray Scanner).

Every depth map is fused into a truncated signed distance field (TSDF) on a voxel grid: for each
LiDAR reading, the voxels within a few centimetres in front of and behind the measured surface
get the signed distance to it, averaged over every frame that saw them. Averaging hundreds of
readings per voxel removes most of the LiDAR's per-pixel noise. The surface (where the distance
is zero) is then extracted with surface nets: one vertex per voxel cell the surface passes
through, at the mean of the cell's edge crossings, and one quad per grid edge it crosses. Surface
nets make smooth, evenly sized triangles, which suits plane fitting for measurements.

numpy only. Coordinates are those of the poses (the capture frame), in metres.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import trimesh

from . import log

# corners of a voxel cell, and its 12 edges as corner pairs
CORNERS = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=np.int64)
EDGES = [(a, b) for a in range(8) for b in range(a + 1, 8) if np.abs(CORNERS[a] - CORNERS[b]).sum() == 1]


@dataclass
class DepthView:
    depth: np.ndarray                       # (H, W) metres, 0 = no reading
    intrinsics: tuple[float, float, float, float]  # fx, fy, cx, cy in depth pixels
    c2w: np.ndarray                         # 4x4, OpenCV camera axes (x right, y down, z forward)


def sample_depth(d: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Depth at sub-pixel positions (pixel centres at integers): bilinear between the four readings
    around a point when they lie on one surface, the nearest reading across depth edges (so edges
    aren't smeared into the gap) or next to missing readings."""
    h, w = d.shape
    u0 = np.clip(np.floor(u).astype(np.int64), 0, w - 1)
    v0 = np.clip(np.floor(v).astype(np.int64), 0, h - 1)
    u1, v1 = np.minimum(u0 + 1, w - 1), np.minimum(v0 + 1, h - 1)
    fu, fv = np.clip(u - u0, 0, 1), np.clip(v - v0, 0, 1)
    d00, d01, d10, d11 = d[v0, u0], d[v0, u1], d[v1, u0], d[v1, u1]
    lo = np.minimum(np.minimum(d00, d01), np.minimum(d10, d11))
    hi = np.maximum(np.maximum(d00, d01), np.maximum(d10, d11))
    smooth = (lo > 0) & (hi - lo < 0.04 + 0.03 * lo)
    bil = (d00 * (1 - fu) + d01 * fu) * (1 - fv) + (d10 * (1 - fu) + d11 * fu) * fv
    near = d[np.minimum(np.round(v).astype(np.int64), h - 1), np.minimum(np.round(u).astype(np.int64), w - 1)]
    return np.where(smooth, bil, near)


class TSDF:
    """A dense TSDF: distance in units of the truncation (float16) and an observation count."""

    def __init__(self, lo: np.ndarray, hi: np.ndarray, voxel: float, trunc_voxels: float = 3.0) -> None:
        self.voxel = float(voxel)
        self.trunc = float(trunc_voxels) * self.voxel
        self.origin = np.asarray(lo, dtype=np.float64)
        self.shape = tuple(int(n) for n in np.ceil((np.asarray(hi) - self.origin) / self.voxel).astype(int) + 1)
        n = int(np.prod(self.shape))
        self.tsdf = np.ones(n, dtype=np.float16)
        self.weight = np.zeros(n, dtype=np.uint16)

    def _samples(self, view: DepthView, stride: int, max_depth: float) -> tuple[np.ndarray, np.ndarray]:
        """(voxel index, distance / truncation) around every reading of one depth map."""
        d = view.depth
        fx, fy, cx, cy = view.intrinsics
        # Rays about one voxel apart where the surface is: sparser leaves voxels no ray passes through
        # (holes); denser only costs time. Far from a coarse depth map that means sub-pixel rays.
        seen = d[(d > 0) & (d <= max_depth)]
        if len(seen) == 0:
            return np.zeros(0, np.int64), np.zeros(0, np.float32)
        step = float(np.clip(self.voxel * min(fx, fy) / np.median(seen), 0.25, stride))
        vv = np.arange(0, d.shape[0], step, dtype=np.float32)
        uu = np.arange(0, d.shape[1], step, dtype=np.float32)
        v, u = np.meshgrid(vv, uu, indexing="ij")
        z = sample_depth(d, u, v)
        ok = (z > 0) & (z <= max_depth)
        u, v, z = u[ok], v[ok], z[ok].astype(np.float32)
        if len(z) == 0:
            return np.zeros(0, np.int64), np.zeros(0, np.float32)
        rays = np.stack([(u - cx) / fx, (v - cy) / fy, np.ones_like(u)], 1)  # z = 1
        steps = np.arange(-self.trunc, self.trunc + 1e-9, self.voxel * 0.5, dtype=np.float32)
        R = view.c2w[:3, :3].astype(np.float32)
        t = view.c2w[:3, 3].astype(np.float32)
        zs = z[:, None] + steps[None, :]                              # (M, S) depth of each sample
        pts = (rays[:, None, :] * zs[..., None]) @ R.T + t             # (M, S, 3) world
        ijk = np.floor((pts - self.origin.astype(np.float32)) / self.voxel).astype(np.int64)
        inside = np.all((ijk >= 0) & (ijk < np.array(self.shape)), axis=-1)
        ijk = ijk[inside]
        zread = np.broadcast_to(z[:, None], zs.shape)[inside]
        # the signed distance is measured at the voxel's centre, not at the sample, so the field is exact
        centre = self.origin + (ijk + 0.5) * self.voxel
        zc = (centre - t) @ R[:, 2]                                    # depth of the centre along the view axis
        sdf = zread - zc
        keep = np.abs(sdf) <= self.trunc
        lin = np.ravel_multi_index(ijk[keep].T, self.shape)
        return lin, (sdf[keep] / self.trunc).astype(np.float32)

    def integrate(self, views: list[DepthView], stride: int = 2, max_depth: float = 6.0) -> None:
        idx, val = zip(*(self._samples(vw, stride, max_depth) for vw in views)) if views else ((), ())
        if not idx:
            return
        lin, vals = np.concatenate(idx), np.concatenate(val)
        if len(lin) == 0:
            return
        u, inv = np.unique(lin, return_inverse=True)
        s = np.bincount(inv, weights=vals)
        c = np.bincount(inv).astype(np.float64)
        w0 = self.weight[u].astype(np.float64)
        t0 = self.tsdf[u].astype(np.float64)
        w1 = w0 + c
        self.tsdf[u] = ((t0 * w0 + s) / w1).astype(np.float16)
        self.weight[u] = np.minimum(w1, 60_000).astype(np.uint16)

    # ------------------------------------------------------------------ surface

    def extract(self, min_weight: int = 3) -> trimesh.Trimesh:
        """The zero surface (surface nets), outward normals pointing into free space."""
        T = self.tsdf.reshape(self.shape).astype(np.float32)
        valid = self.weight.reshape(self.shape) >= min_weight
        neg = T < 0
        nx, ny, nz = self.shape
        cshape = (nx - 1, ny - 1, nz - 1)

        def corner(a, o):
            return a[o[0]:nx - 1 + o[0], o[1]:ny - 1 + o[1], o[2]:nz - 1 + o[2]]

        all_valid = np.ones(cshape, bool)
        any_neg = np.zeros(cshape, bool)
        all_neg = np.ones(cshape, bool)
        for o in CORNERS:
            all_valid &= corner(valid, o)
            cn = corner(neg, o)
            any_neg |= cn
            all_neg &= cn
        active = all_valid & any_neg & ~all_neg
        del all_valid, any_neg, all_neg
        cell_ids = np.flatnonzero(active)
        if len(cell_ids) == 0:
            return trimesh.Trimesh()
        ci = np.stack(np.unravel_index(cell_ids, cshape), 1)

        vals = np.stack([T[ci[:, 0] + o[0], ci[:, 1] + o[1], ci[:, 2] + o[2]] for o in CORNERS], 1)
        acc = np.zeros((len(ci), 3))
        cnt = np.zeros(len(ci))
        for a, b in EDGES:
            va, vb = vals[:, a], vals[:, b]
            cross = (va < 0) != (vb < 0)
            if not cross.any():
                continue
            tt = va[cross] / (va[cross] - vb[cross])
            acc[cross] += CORNERS[a] + tt[:, None] * (CORNERS[b] - CORNERS[a])
            cnt[cross] += 1
        local = acc / np.maximum(cnt, 1)[:, None]
        verts = self.origin + (ci + 0.5 + local) * self.voxel

        faces = []
        for axis in range(3):
            b, c = (axis + 1) % 3, (axis + 2) % 3
            sl0 = [slice(None)] * 3
            sl1 = [slice(None)] * 3
            sl0[axis] = slice(0, -1)
            sl1[axis] = slice(1, None)
            crossing = (neg[tuple(sl0)] != neg[tuple(sl1)]) & valid[tuple(sl0)] & valid[tuple(sl1)]
            p = np.argwhere(crossing)
            p = p[(p[:, b] >= 1) & (p[:, c] >= 1) & (p[:, b] <= cshape[b] - 1) & (p[:, c] <= cshape[c] - 1)
                  & (p[:, axis] <= cshape[axis] - 1)]
            if len(p) == 0:
                continue
            eb = np.zeros(3, np.int64)
            ec = np.zeros(3, np.int64)
            eb[b], ec[c] = 1, 1
            quad_cells = [p, p - eb, p - eb - ec, p - ec]   # normal +axis in this order (cyclic axes)
            ids = []
            for q in quad_cells:
                lin = np.ravel_multi_index(q.T, cshape)
                k = np.searchsorted(cell_ids, lin)
                k = np.minimum(k, len(cell_ids) - 1)
                ids.append(np.where(cell_ids[k] == lin, k, -1))
            ids = np.stack(ids, 1)
            ok = (ids >= 0).all(1)
            ids, p = ids[ok], p[ok]
            inside_first = neg[p[:, 0], p[:, 1], p[:, 2]]        # surface faces +axis when the start is inside
            ids[~inside_first] = ids[~inside_first][:, ::-1]
            faces.append(np.concatenate([ids[:, [0, 1, 2]], ids[:, [0, 2, 3]]]))
        if not faces:
            return trimesh.Trimesh()
        mesh = trimesh.Trimesh(vertices=verts, faces=np.concatenate(faces), process=False)
        mesh.update_faces(mesh.nondegenerate_faces())
        mesh.remove_unreferenced_vertices()
        return mesh


def drop_fragments(mesh: trimesh.Trimesh, min_share: float = 0.002, min_faces: int = 400) -> trimesh.Trimesh:
    """Remove small floating pieces (LiDAR noise around windows and mirrors)."""
    if len(mesh.faces) == 0:
        return mesh
    labels = trimesh.graph.connected_component_labels(mesh.face_adjacency, node_count=len(mesh.faces))
    sizes = np.bincount(labels)
    big = sizes >= max(min_faces, int(min_share * len(mesh.faces)))
    keep = big[labels]
    mesh.update_faces(keep)
    mesh.remove_unreferenced_vertices()
    return mesh


def fuse(views, count: int, *, voxel: float | None = None, max_voxels: float = 40e6, min_voxel: float = 0.015,
         batch: int = 24, stride: int = 2, max_depth: float = 6.0) -> tuple[trimesh.Trimesh, dict]:
    """Fuse depth views into a mesh. `views` is a callable i -> DepthView | None for i in range(count)."""
    # bounds from a sparse pass over the depth
    probe = []
    for i in range(0, count, max(1, count // 60)):
        vw = views(i)
        if vw is None:
            continue
        d = vw.depth
        fx, fy, cx, cy = vw.intrinsics
        v, u = np.mgrid[0:d.shape[0]:8, 0:d.shape[1]:8]
        z = d[v, u]
        ok = (z > 0) & (z <= max_depth)
        pc = np.stack([(u[ok] - cx) / fx * z[ok], (v[ok] - cy) / fy * z[ok], z[ok]], 1)
        probe.append(pc @ vw.c2w[:3, :3].T + vw.c2w[:3, 3])
    if not probe:
        raise ValueError("no depth readings to build a mesh from")
    pts = np.concatenate(probe)
    lo = np.percentile(pts, 0.5, axis=0) - 0.15
    hi = np.percentile(pts, 99.5, axis=0) + 0.15
    volume = float(np.prod(hi - lo))
    voxel = voxel or max(min_voxel, (volume / max_voxels) ** (1 / 3))
    grid = TSDF(lo, hi, voxel)
    log.info(f"voxel grid {grid.shape[0]} x {grid.shape[1]} x {grid.shape[2]} at {voxel * 100:.1f} cm "
             f"({(hi - lo)[0]:.1f} x {(hi - lo)[1]:.1f} x {(hi - lo)[2]:.1f} m)")
    used = 0
    pending: list[DepthView] = []
    last_pct = -1
    for i in range(count):
        vw = views(i)
        if vw is not None:
            pending.append(vw)
            used += 1
        if len(pending) >= batch or (i == count - 1 and pending):
            grid.integrate(pending, stride=stride, max_depth=max_depth)
            pending = []
        pct = int(100 * (i + 1) / count)
        if pct >= last_pct + 5 or i == count - 1:
            print(f"    fusing depth {pct:3d}%|", flush=True)  # read by the app's progress bar
            last_pct = pct
    mesh = grid.extract()
    raw_faces = len(mesh.faces)
    mesh = drop_fragments(mesh)
    info = {"voxel_m": round(voxel, 4), "views": used, "grid": list(grid.shape),
            "triangles": int(len(mesh.faces)), "fragments_removed": int(raw_faces - len(mesh.faces))}
    return mesh, info
