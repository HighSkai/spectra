"""Synthetic two-storey house: a LiDAR-like mesh plus a matching splat in a random frame.

Used by the tests and by `spectra-capture demo`, so the rest of the pipeline (and
the Phase 2 viewer) can be exercised before a real scan exists. Surfaces are
single-sided and face the inside of the house, like a real interior scan.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import trimesh

from .gaussians import Gaussians, logit
from .geometry import Similarity, random_rotation, rot_z, rotmat_to_quat
from .sh import C0

STORY = 3.0          # floor-to-floor
CEIL = (2.7, 2.6)    # ceiling height above each floor
HALF_X, HALF_Z = 6.0, 4.0

# Room footprints in the generator's own (true) world frame: (name, floor, x0, x1, z0, z1)
DEMO_ROOMS = [
    ("Living room", 0, -6.0, 1.0, -4.0, 4.0),
    ("Kitchen", 0, 1.0, 6.0, 0.0, 4.0),
    ("Hall", 0, 1.0, 6.0, -4.0, 0.0),
    ("Bedroom", 1, -6.0, -1.0, -4.0, 4.0),
    ("Study", 1, -1.0, 6.0, -4.0, 4.0),
]


class _Builder:
    def __init__(self) -> None:
        self.v: list[np.ndarray] = []
        self.f: list[np.ndarray] = []
        self.n = 0

    def quad(self, corners, normal) -> None:
        c = np.asarray(corners, dtype=np.float64)
        tri = np.array([[0, 1, 2], [0, 2, 3]])
        if np.dot(np.cross(c[1] - c[0], c[2] - c[0]), normal) < 0:
            tri = tri[:, ::-1]
        self.v.append(c)
        self.f.append(tri + self.n)
        self.n += 4

    def floor(self, x0, x1, z0, z1, y, up=True) -> None:
        self.quad([[x0, y, z0], [x1, y, z0], [x1, y, z1], [x0, y, z1]], [0, 1 if up else -1, 0])

    def wall_x(self, x, z0, z1, y0, y1, nx) -> None:
        self.quad([[x, y0, z0], [x, y0, z1], [x, y1, z1], [x, y1, z0]], [nx, 0, 0])

    def wall_z(self, z, x0, x1, y0, y1, nz) -> None:
        self.quad([[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z]], [0, 0, nz])

    def wall_x2(self, x, z0, z1, y0, y1) -> None:
        self.wall_x(x, z0, z1, y0, y1, 1)
        self.wall_x(x, z0, z1, y0, y1, -1)

    def wall_z2(self, z, x0, x1, y0, y1) -> None:
        self.wall_z(z, x0, x1, y0, y1, 1)
        self.wall_z(z, x0, x1, y0, y1, -1)

    def box(self, cx, cz, sx, sz, y0, y1) -> None:
        """Furniture block: top + four sides (no bottom, it sits on the floor)."""
        x0, x1, z0, z1 = cx - sx / 2, cx + sx / 2, cz - sz / 2, cz + sz / 2
        self.floor(x0, x1, z0, z1, y1, up=True)
        self.wall_x(x0, z0, z1, y0, y1, -1)
        self.wall_x(x1, z0, z1, y0, y1, 1)
        self.wall_z(z0, x0, x1, y0, y1, -1)
        self.wall_z(z1, x0, x1, y0, y1, 1)

    def mesh(self) -> trimesh.Trimesh:
        return trimesh.Trimesh(np.concatenate(self.v), np.concatenate(self.f), process=True)


def house_mesh() -> trimesh.Trimesh:
    """World-frame house: Y-up meters, ground floor at y=0, 12 m (X) x 8 m (Z) footprint."""
    b = _Builder()
    stair_x0, stair_x1, stair_z0, stair_z1 = 3.2, 5.6, -4.0, -2.6
    for level, ceil in enumerate(CEIL):
        y0 = level * STORY
        y1 = y0 + ceil
        if level == 0:
            b.floor(-HALF_X, HALF_X, -HALF_Z, HALF_Z, y0)
        else:  # first-floor slab with a stair opening
            b.floor(-HALF_X, stair_x0, -HALF_Z, HALF_Z, y0)
            b.floor(stair_x1, HALF_X, -HALF_Z, HALF_Z, y0)
            b.floor(stair_x0, stair_x1, stair_z1, HALF_Z, y0)
        if level == 0:  # ceiling under the slab, with the same opening
            b.floor(-HALF_X, stair_x0, -HALF_Z, HALF_Z, y1, up=False)
            b.floor(stair_x1, HALF_X, -HALF_Z, HALF_Z, y1, up=False)
            b.floor(stair_x0, stair_x1, stair_z1, HALF_Z, y1, up=False)
        else:
            b.floor(-HALF_X, HALF_X, -HALF_Z, HALF_Z, y1, up=False)
        top = y0 + (STORY if level == 0 else ceil)
        b.wall_x(-HALF_X, -HALF_Z, HALF_Z, y0, top, 1)
        b.wall_x(HALF_X, -HALF_Z, HALF_Z, y0, top, -1)
        b.wall_z(-HALF_Z, -HALF_X, HALF_X, y0, top, 1)
        b.wall_z(HALF_Z, -HALF_X, HALF_X, y0, top, -1)

    # ground floor: living | kitchen / bath, doors as gaps
    b.wall_x2(1.0, -4.0, 0.4, 0.0, 2.7)
    b.wall_x2(1.0, 1.3, 4.0, 0.0, 2.7)
    b.wall_z2(0.0, 1.0, 2.6, 0.0, 2.7)
    b.wall_z2(0.0, 3.5, 6.0, 0.0, 2.7)
    b.box(-2.5, 0.5, 1.8, 0.9, 0.0, 0.75)     # dining table
    b.box(-4.8, -2.0, 0.9, 2.2, 0.0, 0.45)    # sofa seat
    b.box(-5.6, -2.0, 0.25, 2.2, 0.45, 0.9)   # sofa back
    b.box(3.5, 3.6, 4.0, 0.6, 0.0, 0.9)       # kitchen counter
    b.box(2.0, 2.0, 0.6, 0.6, 0.0, 1.8)       # fridge
    # stairs along +x, 12 steps up to the first floor
    for i in range(12):
        x0 = stair_x0 + i * (stair_x1 - stair_x0) / 12
        b.box(x0 + 0.1, (stair_z0 + stair_z1) / 2, 0.2, stair_z1 - stair_z0, 0.0, (i + 1) * STORY / 12)

    # first floor: two bedrooms
    y = STORY
    b.wall_x2(-1.0, -4.0, -0.5, y, y + 2.6)
    b.wall_x2(-1.0, 0.4, 4.0, y, y + 2.6)
    b.box(-3.5, 1.5, 1.6, 2.0, y, y + 0.5)    # bed
    b.box(-5.6, -2.5, 0.6, 1.4, y, y + 2.0)   # wardrobe
    b.box(2.5, 3.4, 1.4, 0.7, y, y + 0.75)    # desk
    return b.mesh()


@dataclass
class SynthScene:
    world_mesh: trimesh.Trimesh       # in the world frame
    raw_mesh: trimesh.Trimesh         # as a "scanner" exported it
    raw_from_world: Similarity
    splat: Gaussians                  # in the "COLMAP" frame
    world_from_splat: Similarity      # ground truth alignment


def _surface_colors(pts: np.ndarray, normals: np.ndarray, rng) -> np.ndarray:
    col = np.full((len(pts), 3), 0.82)
    floor = normals[:, 1] > 0.9
    ceil = normals[:, 1] < -0.9
    col[floor] = [0.55, 0.40, 0.28]
    col[ceil] = [0.93, 0.93, 0.92]
    wall = ~(floor | ceil)
    tint = 0.5 + 0.5 * np.sin(pts[wall, 0] * 0.7)[:, None] * np.array([0.10, 0.05, -0.08])
    col[wall] = np.clip(np.array([0.80, 0.78, 0.72]) + tint - 0.5, 0, 1)
    stripes = (np.floor(pts[:, 0] * 2) + np.floor(pts[:, 2] * 2)) % 2 == 0
    col[floor & stripes] *= 0.85
    col += rng.normal(0, 0.02, col.shape)
    return np.clip(col, 0.02, 0.98)


def splat_from_mesh(mesh: trimesh.Trimesh, count: int, rng: np.random.Generator,
                    floaters: float = 0.004, outdoor: float = 0.03, sh_degree: int = 3) -> Gaussians:
    pts, fidx = trimesh.sample.sample_surface(mesh, count, seed=int(rng.integers(1 << 30)))
    normals = mesh.face_normals[fidx]
    pts = pts + normals * rng.normal(0, 0.004, (count, 1))

    # local frame: z axis = surface normal (smallest scale)
    a = np.where(np.abs(normals[:, :1]) < 0.9, np.array([[1.0, 0, 0]]), np.array([[0, 1.0, 0]]))
    t1 = np.cross(normals, a)
    t1 /= np.linalg.norm(t1, axis=1, keepdims=True)
    t2 = np.cross(normals, t1)
    R = np.stack([t1, t2, normals], axis=2)
    quats = rotmat_to_quat(R)
    size = rng.uniform(0.015, 0.045, (count, 1))
    scales = np.concatenate([size, size * rng.uniform(0.6, 1.0, (count, 1)), size * 0.08], axis=1)
    col = _surface_colors(pts, normals, rng)
    k = (sh_degree + 1) ** 2 - 1
    g = Gaussians(pts, np.log(scales), quats, rng.normal(2.5, 0.6, count),
                  (col - 0.5) / C0, rng.normal(0, 0.006, (count, k, 3)))

    lo, hi = mesh.bounds
    parts = [g]
    nf = int(count * floaters)
    if nf:
        p = rng.uniform(lo - 0.5, hi + 0.5, (nf, 3))
        parts.append(_blobs(p, rng, 0.05, 0.3, logit(rng.uniform(0.05, 0.35, nf)), k))
    no = int(count * outdoor)
    if no:
        ang = rng.uniform(0, 2 * np.pi, no)
        rad = rng.uniform(12, 25, no)
        p = np.stack([np.cos(ang) * rad, rng.uniform(0, 6, no), np.sin(ang) * rad], 1)
        parts.append(_blobs(p, rng, 0.2, 0.8, rng.normal(2.0, 0.5, no), k))
    return Gaussians.concat(parts)


def _blobs(p, rng, smin, smax, op_logits, k) -> Gaussians:
    n = len(p)
    q = rng.normal(size=(n, 4))
    return Gaussians(p, np.log(rng.uniform(smin, smax, (n, 3))), q / np.linalg.norm(q, axis=1, keepdims=True),
                     op_logits, rng.normal(0, 0.35, (n, 3)), rng.normal(0, 0.02, (n, k, 3)))


def make_scene(seed: int = 7, splat_count: int = 120_000, sh_degree: int = 3) -> SynthScene:
    rng = np.random.default_rng(seed)
    world = house_mesh()

    # A scanner export: Z-up, centimetres, arbitrary heading and origin.
    raw_from_world = (Similarity(1.0, rot_z(23.0), [150.0, -320.0, 0.0])
                      @ Similarity(100.0, np.eye(3), np.zeros(3))
                      @ Similarity(1.0, np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float), np.zeros(3)))
    raw = world.copy()
    raw.apply_transform(raw_from_world.matrix())

    # The splat lives in an arbitrary SfM frame (unknown scale, rotation, origin).
    world_from_splat = Similarity(3.2, random_rotation(rng), [1.3, -0.4, 2.2])
    splat_world = splat_from_mesh(world, splat_count, rng, sh_degree=sh_degree)
    splat = splat_world.transformed(world_from_splat.inverse())
    return SynthScene(world, raw, raw_from_world, splat, world_from_splat)


# --------------------------------------------------------------------------- posed capture (phone-style)


def raycast(tris: np.ndarray, origin: np.ndarray, dirs: np.ndarray, chunk: int = 2048
            ) -> tuple[np.ndarray, np.ndarray]:
    """Möller-Trumbore against every triangle (fine for the few hundred of the demo house).

    `dirs` need not be unit length: the returned t is in units of `dirs`, so a camera ray with
    z = 1 in camera space gives z-depth directly. Returns (t, face index); t = inf on a miss.
    """
    v0, e1, e2 = tris[:, 0], tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    s = origin[None, :] - v0
    t_out = np.full(len(dirs), np.inf)
    f_out = np.full(len(dirs), -1)
    for a in range(0, len(dirs), chunk):
        d = dirs[a:a + chunk]
        p = np.cross(d[:, None, :], e2[None])
        det = np.einsum("mk,nmk->nm", e1, p)
        ok = np.abs(det) > 1e-12
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        u = np.einsum("mk,nmk->nm", s, p) * inv
        q = np.cross(s, e1)
        v = np.einsum("nk,mk->nm", d, q) * inv
        t = np.einsum("mk,mk->m", e2, q)[None, :] * inv
        hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-4)
        t = np.where(hit, t, np.inf)
        j = np.argmin(t, axis=1)
        t_out[a:a + chunk] = t[np.arange(len(d)), j]
        f_out[a:a + chunk] = np.where(np.isfinite(t_out[a:a + chunk]), j, -1)
    return t_out, f_out


def _look(eye: np.ndarray, target: np.ndarray) -> np.ndarray:
    """Camera-to-world, OpenGL camera axes (x right, y up, looking down -z), as ARKit reports it."""
    f = target - eye
    f /= np.linalg.norm(f)
    r = np.cross(f, [0.0, 1.0, 0.0])
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = r, u, -f, eye
    return M


def demo_camera_path(n: int) -> list[np.ndarray]:
    """A scan of the ground-floor living room, the way you'd walk it with a phone.

    First half: a slow loop through the middle of the room, looking out at the walls and furniture.
    Second half: a wider loop along the walls, looking back across the room and down at the floor.
    """
    out = []
    half = (n + 1) // 2
    for i in range(half):
        a = 2 * np.pi * i / half
        eye = np.array([-2.6 + 1.3 * np.cos(a), 1.35 + 0.1 * np.sin(3 * a), 0.2 + 1.6 * np.sin(a)])
        look = a + np.pi / 2 + 0.5 * np.sin(2 * a)
        target = eye + np.array([np.cos(look) * 3.0, -0.45, np.sin(look) * 3.0])
        out.append(_look(eye, target))
    for i in range(n - half):
        a = 2 * np.pi * (i + 0.5) / (n - half)
        eye = np.array([-2.6 + 2.6 * np.cos(a), 1.55 + 0.1 * np.sin(2 * a), 0.2 + 3.0 * np.sin(a)])
        target = np.array([-2.6 + 0.8 * np.cos(a + 2.2), 0.2, 0.2 + 1.0 * np.sin(a + 2.2)])
        out.append(_look(eye, target))
    return out


CAPTURE_FROM_WORLD = Similarity(1.0, np.array([[np.cos(0.65), 0, np.sin(0.65)], [0, 1, 0],
                                               [-np.sin(0.65), 0, np.cos(0.65)]]), [0.8, -1.35, 2.4])


def make_posed_export(folder, frames: int = 48, size: tuple[int, int] = (192, 144), fov_deg: float = 64.0,
                      layout: str = "row-major", seed: int = 3) -> dict:
    """A 3d Scanner App style "All Data" export of the demo house, plus the mesh as export.obj.

    The capture frame is ARKit-like (Y-up, metres, arbitrary heading and origin), the photos are
    shaded with a texture so they have detail, and depth is 16-bit millimetres at half resolution.
    """
    from pathlib import Path

    from PIL import Image

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    world = house_mesh()
    tris = world.triangles
    normals = world.face_normals
    W, H = size
    f = 0.5 * W / np.tan(np.radians(fov_deg) / 2)
    K = np.array([[f, 0, (W - 1) / 2], [0, f, (H - 1) / 2], [0, 0, 1]])
    v, u = np.mgrid[0:H, 0:W]
    pix = np.stack([(u.ravel() - K[0, 2]) / f, (v.ravel() - K[1, 2]) / f, np.ones(W * H)], 1)  # OpenCV cam
    M_cw = CAPTURE_FROM_WORLD.matrix()
    light = np.array([0.3, 0.8, 0.5]) / np.linalg.norm([0.3, 0.8, 0.5])

    for i, c2w_gl in enumerate(demo_camera_path(frames)):
        R_cv = c2w_gl[:3, :3] @ np.diag([1.0, -1.0, -1.0])
        dirs = pix @ R_cv.T
        t, face = raycast(tris, c2w_gl[:3, 3], dirs)
        hit = np.isfinite(t)
        p = c2w_gl[:3, 3] + dirs * np.where(hit, t, 0)[:, None]
        n = normals[np.maximum(face, 0)]
        base = _surface_colors(p, n, rng)
        check = ((np.floor(p[:, 0] * 5) + np.floor(p[:, 1] * 5) + np.floor(p[:, 2] * 5)) % 2)[:, None]
        shade = 0.55 + 0.45 * np.abs(n @ light)[:, None]
        rgb = np.where(hit[:, None], base * shade * (0.82 + 0.18 * check), 0.05)
        img = (np.clip(rgb, 0, 1).reshape(H, W, 3) * 255).astype(np.uint8)
        Image.fromarray(img).save(folder / f"frame_{i:05d}.jpg", quality=92)

        # LiDAR depth: its own, coarser grid (pixel centres map onto the photo's, like ARKit's 256x192)
        dW, dH = W // 2, H // 2
        dv, du = np.mgrid[0:dH, 0:dW]
        cu, cv = (du.ravel() + 0.5) * 2 - 0.5, (dv.ravel() + 0.5) * 2 - 0.5
        dpix = np.stack([(cu - K[0, 2]) / f, (cv - K[1, 2]) / f, np.ones(dW * dH)], 1)
        td, _ = raycast(tris, c2w_gl[:3, 3], dpix @ R_cv.T)
        depth = np.where(np.isfinite(td), td, 0.0).reshape(dH, dW)
        depth[depth > 6.5] = 0.0  # LiDAR range
        Image.fromarray((depth * 1000).round().astype(np.uint16)).save(folder / f"depth_{i:05d}.png")
        Image.fromarray(np.where(depth > 0, 2, 0).astype(np.uint8)).save(folder / f"conf_{i:05d}.png")

        pose = M_cw @ c2w_gl
        flat = pose.ravel() if layout == "row-major" else pose.T.ravel()
        meta = {"cameraPoseARFrame": flat.tolist(), "intrinsics": K.ravel().tolist(), "frame_index": i,
                "time": i / 3.0, "averageVelocity": 0.12, "averageAngularVelocity": 0.2}
        (folder / f"frame_{i:05d}.json").write_text(__import__("json").dumps(meta), encoding="utf-8")

    mesh = world.copy()
    mesh.apply_transform(M_cw)
    mesh.export(str(folder / "export.obj"))
    return {"frames": frames, "size": size, "capture_from_world": CAPTURE_FROM_WORLD.to_json()}
