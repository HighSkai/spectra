"""Posed captures: photos + LiDAR depth + the phone's own camera poses.

An iPhone running ARKit knows where the camera was for every photo, in metres, with +Y up. A
"posed" export keeps that, so Spectra can train the splat on those poses directly (no COLMAP,
no scale guess) and register them to the LiDAR mesh exported from the same scan.

Readers:
* 3d Scanner App "All Data" export: frame_00000.jpg + frame_00000.json (cameraPoseARFrame,
  intrinsics), depth_00000.png (16-bit, millimetres) and conf_00000.png (0-2)
* nerfstudio transforms.json (fl_x/fl_y/cx/cy, frames[].transform_matrix, optional
  depth_file_path), which Record3D, Polycam (via ns-process-data) and others produce
* Stray Scanner (free): rgb.mp4 + depth/ + confidence/ + odometry.csv (stray.py)

When the export has no mesh (Stray Scanner never does), the LiDAR mesh is built from the depth
maps themselves (fusion.py), in the photos' own frame.

Both normally store camera-to-world matrices with OpenGL camera axes (x right, y up, looking
down -z). Neither the matrix layout nor the axes are taken on trust: a rigid transform's bottom
row must be (0, 0, 0, 1), and the right axis convention is the one under which LiDAR depth from
different photos lands on the same surfaces.

Output (posed/), a COLMAP-format dataset that gsplat's trainer reads as is:
  images/        the selected photos (long side <= 1600 px)
  sparse/0/      cameras.bin, images.bin, points3D.bin  (world frame, metres)
  summary.json   what was read, kept and detected, and how well it registered to the mesh
"""

from __future__ import annotations

import json
import re
import shutil
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

from . import log
from .geometry import Similarity, rotmat_to_quat
from .paths import ScenePaths
from .tools import ToolError

GL_TO_CV = np.diag([1.0, -1.0, -1.0, 1.0])
AXES = {"opengl": GL_TO_CV, "opencv": np.eye(4)}
IMAGE_EXTS = (".jpg", ".jpeg", ".png")
MESH_EXTS = (".obj", ".glb", ".gltf", ".ply")
MAX_LONG_SIDE = 1600
MAX_EXTRACT_BYTES = 40 * 1024 ** 3
FUSED_MESH = "lidar-fused.ply"
PINHOLE = 1  # COLMAP camera model id


@dataclass
class PosedFrame:
    name: str
    image: Path
    K: np.ndarray              # 3x3, in pixels of `image` as stored
    width: int
    height: int
    c2w: np.ndarray            # 4x4 camera-to-capture-frame, axes as stored in the export
    depth: Path | None = None
    conf: Path | None = None
    motion: float | None = None  # speed + turn rate reported by the app, if any


@dataclass
class PosedCapture:
    format: str
    root: Path
    frames: list[PosedFrame]
    layout: str = "row-major"
    depth_scale: float = 0.001
    notes: list[str] = field(default_factory=list)
    depth_frames: list[PosedFrame] = field(default_factory=list)  # all frames with depth, if more than `frames`


# --------------------------------------------------------------------------- staging


def safe_extract(archive: Path, dest: Path) -> None:
    """Unzip without letting a member escape `dest` (absolute paths, `..`)."""
    dest = dest.resolve()
    with zipfile.ZipFile(archive) as z:
        total = sum(i.file_size for i in z.infolist())
        if total > MAX_EXTRACT_BYTES:
            raise ToolError(f"{archive.name} unpacks to {total / 1e9:.0f} GB - too large")
        for info in z.infolist():
            target = (dest / info.filename).resolve()
            if target != dest and dest not in target.parents:
                raise ToolError(f"{archive.name}: refusing to extract {info.filename!r} outside the project")
        z.extractall(dest)


def stage(source: Path, dest: Path) -> None:
    """Copy (or unzip) an export into the project, so it survives the phone export being deleted."""
    source = source.expanduser().resolve()
    if not source.exists():
        raise ToolError(f"capture not found: {source}")
    dest.mkdir(parents=True, exist_ok=True)
    if dest.resolve() in (source, *source.parents):
        return  # already inside the project (a re-run)
    if source.is_file() and source.suffix.lower() == ".zip":
        log.info(f"unpacking {source.name}")
        safe_extract(source, dest)
    elif source.is_dir():
        log.info(f"copying {source}")
        shutil.copytree(source, dest / source.name, dirs_exist_ok=True)
    else:
        raise ToolError(f"{source}: expected a folder or a .zip export")


def find_capture_root(folder: Path, max_depth: int = 4) -> Path | None:
    """The folder holding frame_*.json, transforms.json or a Stray Scanner export (often nested)."""
    queue = [(folder, 0)]
    while queue:
        d, depth = queue.pop(0)
        if ((d / "transforms.json").exists() or next(d.glob("frame_*.json"), None) is not None
                or ((d / "odometry.csv").exists() and (d / "rgb.mp4").exists())):
            return d
        if depth < max_depth:
            queue += [(c, depth + 1) for c in sorted(d.iterdir()) if c.is_dir() and not c.name.startswith(".")]
    return None


def find_mesh(folder: Path) -> Path | None:
    """A mesh file inside an export, preferring OBJ/glTF (PLY is often a point cloud)."""
    found = [p for p in folder.rglob("*") if p.suffix.lower() in MESH_EXTS and p.is_file()
             and "point" not in p.stem.lower() and p.name != FUSED_MESH]
    found.sort(key=lambda p: (MESH_EXTS.index(p.suffix.lower()), -p.stat().st_size))
    return found[0] if found else None


# --------------------------------------------------------------------------- readers


def as_matrices(flat: np.ndarray) -> tuple[np.ndarray, str]:
    """(N, 16) pose arrays -> (N, 4, 4), deciding row- vs column-major from where (0,0,0,1) sits."""
    flat = np.asarray(flat, dtype=np.float64).reshape(-1, 16)
    row_bottom = np.abs(flat[:, 12:15]).max(1).mean() + np.abs(flat[:, 15] - 1).mean()
    col_bottom = np.abs(flat[:, [3, 7, 11]]).max(1).mean() + np.abs(flat[:, 15] - 1).mean()
    if row_bottom <= col_bottom:
        return flat.reshape(-1, 4, 4), "row-major"
    return flat.reshape(-1, 4, 4).transpose(0, 2, 1), "column-major"


def as_intrinsics(flat) -> np.ndarray:
    f = np.asarray(flat, dtype=np.float64).reshape(9)
    K = f.reshape(3, 3)
    if abs(K[0, 2]) < 1 and abs(K[2, 0]) > 1:  # column-major: cx, cy in the bottom row
        K = K.T
    return K


def _index(p: Path) -> int:
    m = re.search(r"(\d+)", p.stem)
    return int(m.group(1)) if m else 0


def _first(folder: Path, stem: str, exts) -> Path | None:
    for e in exts:
        p = folder / f"{stem}{e}"
        if p.exists():
            return p
    return None


def read_3dscanner(root: Path) -> PosedCapture:
    metas = sorted(root.glob("frame_*.json"), key=_index)
    raw_poses, raw_k, items = [], [], []
    for m in metas:
        try:
            d = json.loads(m.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        pose = d.get("cameraPoseARFrame") or d.get("cameraPose") or d.get("pose")
        intr = d.get("intrinsics") or d.get("cameraIntrinsics")
        if pose is None or intr is None or len(pose) != 16 or len(intr) != 9:
            continue
        idx = m.stem.split("_", 1)[1]
        img = _first(root, f"frame_{idx}", IMAGE_EXTS)
        if img is None:
            continue
        motion = None
        if "averageVelocity" in d or "averageAngularVelocity" in d:
            motion = float(d.get("averageVelocity") or 0) + float(d.get("averageAngularVelocity") or 0)
        raw_poses.append(pose)
        raw_k.append(intr)
        items.append((f"frame_{idx}", img, _first(root, f"depth_{idx}", (".png", ".npy")),
                      _first(root, f"conf_{idx}", (".png",)), motion))
    if not items:
        raise ToolError(f"{root}: no readable frame_*.json with cameraPoseARFrame + intrinsics")
    poses, layout = as_matrices(np.array(raw_poses))
    frames = []
    for (name, img, depth, conf, motion), c2w, k in zip(items, poses, raw_k):
        with Image.open(img) as im:
            w, h = im.size
        frames.append(PosedFrame(name, img, as_intrinsics(k), w, h, c2w, depth, conf, motion))
    return PosedCapture("3d Scanner App", root, frames, layout)


def read_transforms(root: Path) -> PosedCapture:
    d = json.loads((root / "transforms.json").read_text(encoding="utf-8"))
    frames = []
    notes = []
    if d.get("applied_scale") not in (None, 1, 1.0):
        notes.append(f"transforms.json was rescaled by {d['applied_scale']}; measurements depend on the "
                     "LiDAR mesh, not on these poses")
    for i, f in enumerate(d.get("frames", [])):
        img = root / f["file_path"]
        if not img.suffix:
            img = _first(img.parent, img.name, IMAGE_EXTS) or img
        if not img.exists():
            continue
        w, h = f.get("w", d.get("w")), f.get("h", d.get("h"))
        if not w or not h:
            with Image.open(img) as im:
                w, h = im.size
        fx = f.get("fl_x", d.get("fl_x"))
        if fx is None:
            raise ToolError("transforms.json has no fl_x (focal length)")
        fy = f.get("fl_y", d.get("fl_y", fx))
        cx = f.get("cx", d.get("cx", w / 2))
        cy = f.get("cy", d.get("cy", h / 2))
        K = np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1]], dtype=np.float64)
        depth = root / f["depth_file_path"] if f.get("depth_file_path") else None
        frames.append(PosedFrame(img.stem or f"frame_{i:05d}", img, K, int(w), int(h),
                                 np.asarray(f["transform_matrix"], dtype=np.float64).reshape(4, 4),
                                 depth if depth and depth.exists() else None))
    if not frames:
        raise ToolError(f"{root / 'transforms.json'}: no frames with existing images")
    cap = PosedCapture("transforms.json", root, frames, "row-major", notes=notes)
    if "depth_unit_scale_factor" in d:
        cap.depth_scale = float(d["depth_unit_scale_factor"])
    return cap


def read_capture(root: Path) -> PosedCapture:
    if (root / "transforms.json").exists():
        return read_transforms(root)
    return read_3dscanner(root)


# --------------------------------------------------------------------------- depth


def load_raw_depth(path: Path) -> np.ndarray:
    if path.suffix.lower() == ".npy":
        return np.load(path).astype(np.float32)
    with Image.open(path) as im:
        return np.asarray(im).astype(np.float32)


def guess_depth_scale(raws: list[np.ndarray], default: float) -> float:
    """Units of stored depth: whatever makes a typical indoor depth 0.15-10 m."""
    vals = np.concatenate([r[r > 0].ravel()[::7] for r in raws if (r > 0).any()]) if raws else np.array([])
    if len(vals) == 0:
        return default
    med = float(np.median(vals))
    for s in (default, 0.001, 1.0, 0.0001, 0.01):
        if 0.15 <= med * s <= 10.0:
            return s
    return default


def load_depth(frame: PosedFrame, scale: float, min_conf: int = 2) -> np.ndarray | None:
    """Depth in metres (0 = no reading), with low-confidence LiDAR pixels removed."""
    if frame.depth is None:
        return None
    d = load_raw_depth(frame.depth) * scale
    if d.ndim == 3:
        d = d[..., 0]
    if frame.conf is not None:
        with Image.open(frame.conf) as im:
            c = np.asarray(im)
        if c.ndim == 3:
            c = c[..., 0]
        if c.shape == d.shape:
            d = np.where(c >= min_conf, d, 0.0)
    d[(d < 0.05) | (d > 8.0) | ~np.isfinite(d)] = 0.0
    return d


def depth_intrinsics(K: np.ndarray, img_w: int, img_h: int, dw: int, dh: int) -> tuple[float, float, float, float]:
    sx, sy = dw / img_w, dh / img_h
    return K[0, 0] * sx, K[1, 1] * sy, (K[0, 2] + 0.5) * sx - 0.5, (K[1, 2] + 0.5) * sy - 0.5


def backproject(depth: np.ndarray, frame: PosedFrame, c2w_cv: np.ndarray, stride: int = 1
                ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """World points from a depth map, plus the image pixel (u, v) each came from."""
    dh, dw = depth.shape
    fx, fy, cx, cy = depth_intrinsics(frame.K, frame.width, frame.height, dw, dh)
    v, u = np.mgrid[0:dh:stride, 0:dw:stride]
    z = depth[v, u]
    m = z > 0
    u, v, z = u[m].astype(np.float64), v[m].astype(np.float64), z[m].astype(np.float64)
    pc = np.stack([(u - cx) / fx * z, (v - cy) / fy * z, z], 1)
    pw = pc @ c2w_cv[:3, :3].T + c2w_cv[:3, 3]
    iu = (u + 0.5) * frame.width / dw - 0.5
    iv = (v + 0.5) * frame.height / dh - 0.5
    return pw, iu, iv


def _forward(c2w_cv: np.ndarray) -> np.ndarray:
    return c2w_cv[:3, 2]


def check_pairs(frames: list[PosedFrame], flip: np.ndarray, max_pairs: int = 40) -> list[tuple[int, int]]:
    """Frame pairs that moved enough to tell axis conventions apart but still look at the same thing."""
    c2w = [f.c2w @ flip for f in frames]
    centers = np.array([m[:3, 3] for m in c2w])
    fwd = np.array([_forward(m) for m in c2w])
    pairs = []
    for i in range(len(frames)):
        for j in range(i + 1, min(len(frames), i + 40)):
            base = np.linalg.norm(centers[j] - centers[i])
            if 0.15 <= base <= 1.5 and float(fwd[i] @ fwd[j]) > np.cos(np.radians(35)):
                pairs.append((i, j))
                break
    if len(pairs) > max_pairs:
        pairs = [pairs[k] for k in np.linspace(0, len(pairs) - 1, max_pairs).astype(int)]
    return pairs


def depth_agreement(frames: list[PosedFrame], depths: list[np.ndarray | None], flip: np.ndarray,
                    pairs: list[tuple[int, int]]) -> tuple[float, float]:
    """(median |depth disagreement| in metres, share of points that land on a reading) over the pairs."""
    errs, landed, total = [], 0, 0
    for i, j in pairs:
        di, dj = depths[i], depths[j]
        if di is None or dj is None:
            continue
        pw, _, _ = backproject(di, frames[i], frames[i].c2w @ flip, stride=4)
        cj = frames[j].c2w @ flip
        pc = (pw - cj[:3, 3]) @ cj[:3, :3]
        dh, dw = dj.shape
        fx, fy, cx, cy = depth_intrinsics(frames[j].K, frames[j].width, frames[j].height, dw, dh)
        total += len(pc)
        z = pc[:, 2]
        ok = z > 0.05
        u = np.round(pc[ok, 0] / z[ok] * fx + cx).astype(int)
        v = np.round(pc[ok, 1] / z[ok] * fy + cy).astype(int)
        inside = (u >= 0) & (u < dw) & (v >= 0) & (v < dh)
        zj = dj[v[inside], u[inside]]
        have = zj > 0
        landed += int(have.sum())
        errs.append(np.abs(z[ok][inside][have] - zj[have]))
    if not errs or landed == 0:
        return float("inf"), 0.0
    return float(np.median(np.concatenate(errs))), landed / max(total, 1)


def detect_axes(cap: PosedCapture, depths: list[np.ndarray | None]) -> tuple[str, dict]:
    """Which camera axes the poses use, judged by multi-view LiDAR agreement."""
    scores = {}
    for name, flip in AXES.items():
        pairs = check_pairs(cap.frames, flip)
        err, share = depth_agreement(cap.frames, depths, flip, pairs)
        scores[name] = {"median_error_m": err, "landed": share, "pairs": len(pairs)}
    usable = {k: v for k, v in scores.items() if v["pairs"] and np.isfinite(v["median_error_m"])}
    if not usable:
        cap.notes.append("couldn't check camera axes (no depth, or the phone barely moved); assumed OpenGL")
        return "opengl", scores
    best = min(usable, key=lambda k: usable[k]["median_error_m"] / max(usable[k]["landed"], 1e-3))
    return best, scores


# --------------------------------------------------------------------------- frame selection


def _sharpness(path: Path) -> float:
    from .frames import sharpness

    return sharpness(path, 320)


def select_frames(frames: list[PosedFrame], flip: np.ndarray, max_frames: int = 600,
                  min_move: float = 0.04, min_turn_deg: float = 4.0, min_sharpness: float = 0.35) -> list[int]:
    """Sharp frames that each add a new viewpoint, at most `max_frames`."""
    if not frames:
        return []
    sharp = np.array([_sharpness(f.image) for f in frames])
    r = 6
    pad = np.pad(sharp, r, mode="edge")
    local = np.array([np.median(pad[i:i + 2 * r + 1]) for i in range(len(sharp))])
    ok = sharp >= min_sharpness * np.maximum(local, 1e-6)
    keep: list[int] = []
    last = None
    cos_t = np.cos(np.radians(min_turn_deg))
    for i, f in enumerate(frames):
        if not ok[i]:
            continue
        m = f.c2w @ flip
        if last is not None:
            moved = np.linalg.norm(m[:3, 3] - last[:3, 3])
            turned = float(_forward(m) @ _forward(last))
            if moved < min_move and turned > cos_t:
                continue
        keep.append(i)
        last = m
    if len(keep) > max_frames:
        keep = [keep[k] for k in np.linspace(0, len(keep) - 1, max_frames).round().astype(int)]
    return keep


# --------------------------------------------------------------------------- points + registration


def voxel_unique(points: np.ndarray, colors: np.ndarray, voxel: float) -> tuple[np.ndarray, np.ndarray]:
    keys = np.floor(points / voxel).astype(np.int64)
    _, first = np.unique(keys, axis=0, return_index=True)
    return points[first], colors[first]


def depth_cloud(cap: PosedCapture, idx: list[int], depths: list[np.ndarray | None], flip: np.ndarray,
                voxel: float = 0.015, max_points: int = 400_000) -> tuple[np.ndarray, np.ndarray]:
    """Coloured LiDAR points in the capture frame (training initialisation and registration)."""
    pts, cols = [], []
    for i in idx:
        d = depths[i]
        if d is None:
            continue
        f = cap.frames[i]
        pw, iu, iv = backproject(d, f, f.c2w @ flip, stride=2)
        with Image.open(f.image) as im:
            rgb = np.asarray(im.convert("RGB"))
        u = np.clip(np.round(iu).astype(int), 0, f.width - 1)
        v = np.clip(np.round(iv).astype(int), 0, f.height - 1)
        pts.append(pw)
        cols.append(rgb[v, u])
    if not pts:
        return np.zeros((0, 3)), np.zeros((0, 3), np.uint8)
    p, c = voxel_unique(np.concatenate(pts), np.concatenate(cols), voxel)
    if len(p) > max_points:
        sel = np.random.default_rng(0).choice(len(p), max_points, replace=False)
        p, c = p[sel], c[sel]
    return p, c


def register(cloud: np.ndarray, mesh_pts: np.ndarray, mesh_normals: np.ndarray,
             world_from_raw: Similarity) -> tuple[Similarity, dict]:
    """world_from_capture. The mesh usually shares the photos' frame (same scan session); else search."""
    from .align import EVAL_THRESHOLD, FINE_SCHEDULE, auto_initial
    from .icp import evaluate, icp, icp_point_to_plane, plane_residuals

    rng = np.random.default_rng(0)
    src = cloud if len(cloud) <= 60_000 else cloud[rng.choice(len(cloud), 60_000, replace=False)]
    tree = cKDTree(mesh_pts)
    f0, _ = evaluate(src, tree, world_from_raw, EVAL_THRESHOLD)
    notes = []
    if f0 >= 0.3:
        res = icp(src, mesh_pts, world_from_raw, (0.2, 0.1, 0.05, 0.03, 0.02), iters=30, with_scale=False,
                  tree=tree)
        method = "shared frame + ICP"
    else:
        best, _, ambiguous = auto_initial(src, mesh_pts, mesh_normals, tree, rng)
        res = icp(src, mesh_pts, best.sim, FINE_SCHEDULE, iters=30, with_scale=True, tree=tree)
        method = "automatic + ICP"
        notes.append("the mesh and the photos were not in the same frame; matched them automatically")
        if ambiguous:
            notes.append("two orientations fit about equally well (symmetric room?) - check the splat in the viewer")
        if abs(res.sim.s - 1.0) > 0.02:
            notes.append(f"the photos needed scaling by {res.sim.s:.3f} to fit the mesh; the mesh's scale is kept")
    sim = icp_point_to_plane(src, mesh_pts, mesh_normals, res.sim, tree=tree)
    r = plane_residuals(src, mesh_pts, mesh_normals, tree, sim, radius=0.1)
    near = np.isfinite(r)
    inl = near & (np.abs(np.nan_to_num(r, nan=1.0)) < 0.03)
    fitness = float(inl.mean())
    rmse = float(np.sqrt(np.mean(r[inl] ** 2))) if inl.any() else float("inf")
    return sim, {"method": method + " + point-to-plane", "fitness": round(fitness, 4), "rmse_m": round(rmse, 4),
                 "initial_fitness": round(f0, 4), "notes": notes}


# --------------------------------------------------------------------------- COLMAP binary model


def write_cameras_bin(path: Path, cams: list[tuple[int, int, int, float, float, float, float]]) -> None:
    with open(path, "wb") as f:
        f.write(struct.pack("<Q", len(cams)))
        for cid, w, h, fx, fy, cx, cy in cams:
            f.write(struct.pack("<iiQQ", cid, PINHOLE, w, h))
            f.write(struct.pack("<4d", fx, fy, cx, cy))


def write_images_bin(path: Path, images: list[tuple[int, np.ndarray, np.ndarray, int, str]]) -> None:
    with open(path, "wb") as f:
        f.write(struct.pack("<Q", len(images)))
        for iid, q, t, cid, name in images:
            f.write(struct.pack("<i4d3di", iid, *q, *t, cid))
            f.write(name.encode("utf-8") + b"\x00")
            f.write(struct.pack("<Q", 0))


POINT3D = np.dtype([("id", "<u8"), ("xyz", "<f8", 3), ("rgb", "u1", 3), ("error", "<f8"), ("track", "<u8")])


def write_points3d_bin(path: Path, pts: np.ndarray, rgb: np.ndarray) -> None:
    rec = np.zeros(len(pts), dtype=POINT3D)  # packed: 51 bytes per point, as COLMAP writes them
    rec["id"] = np.arange(1, len(pts) + 1)
    rec["xyz"] = pts
    rec["rgb"] = rgb
    with open(path, "wb") as f:
        f.write(struct.pack("<Q", len(pts)))
        f.write(rec.tobytes())


def read_cameras_bin(path: Path) -> dict[int, tuple]:
    out = {}
    with open(path, "rb") as f:
        (n,) = struct.unpack("<Q", f.read(8))
        for _ in range(n):
            cid, model, w, h = struct.unpack("<iiQQ", f.read(24))
            out[cid] = (model, w, h, struct.unpack("<4d", f.read(32)))
    return out


def read_images_bin(path: Path) -> dict[int, tuple]:
    out = {}
    with open(path, "rb") as f:
        (n,) = struct.unpack("<Q", f.read(8))
        for _ in range(n):
            iid, *rest = struct.unpack("<i4d3di", f.read(64))
            q, t, cid = np.array(rest[:4]), np.array(rest[4:7]), rest[7]
            name = b""
            while (ch := f.read(1)) != b"\x00":
                name += ch
            (npts,) = struct.unpack("<Q", f.read(8))
            f.read(24 * npts)
            out[iid] = (q, t, cid, name.decode("utf-8"))
    return out


def read_points3d_bin(path: Path) -> np.ndarray:
    pts = []
    with open(path, "rb") as f:
        (n,) = struct.unpack("<Q", f.read(8))
        for _ in range(n):
            _, x, y, z, _r, _g, _b, _err, tl = struct.unpack("<Q3d3BdQ", f.read(51))
            f.read(8 * tl)
            pts.append((x, y, z))
    return np.array(pts).reshape(-1, 3)


def write_dataset(paths: ScenePaths, cap: PosedCapture, idx: list[int], flip: np.ndarray,
                  world_from_capture: Similarity, points: np.ndarray, colors: np.ndarray) -> list[str]:
    images_dir, sparse = paths.posed_images, paths.posed_sparse
    for old in [images_dir, *images_dir.parent.glob("images_*")]:  # images_2 etc.: smaller copies for training
        if old.is_dir():
            shutil.rmtree(old)
    images_dir.mkdir(parents=True)
    sparse.mkdir(parents=True, exist_ok=True)
    cams, imgs, names = [], [], []
    sim = world_from_capture
    for n, i in enumerate(idx, start=1):
        f = cap.frames[i]
        name = f"{n:05d}.jpg"
        K = f.K.copy()
        w, h = f.width, f.height
        scale = min(1.0, MAX_LONG_SIDE / max(w, h))
        with Image.open(f.image) as im:
            im = im.convert("RGB")
            if scale < 1.0:
                w, h = round(w * scale), round(h * scale)
                sx, sy = w / f.width, h / f.height
                im = im.resize((w, h), Image.Resampling.LANCZOS)
                K[0, 0] *= sx
                K[1, 1] *= sy
                K[0, 2] = (K[0, 2] + 0.5) * sx - 0.5
                K[1, 2] = (K[1, 2] + 0.5) * sy - 0.5
            im.save(images_dir / name, quality=95)
        c2w = f.c2w @ flip
        R_wc = sim.R @ c2w[:3, :3]
        center = sim.apply(c2w[:3, 3][None])[0]
        R_cw = R_wc.T
        cams.append((n, w, h, K[0, 0], K[1, 1], K[0, 2], K[1, 2]))
        imgs.append((n, rotmat_to_quat(R_cw), -R_cw @ center, n, name))
        names.append(name)
    write_cameras_bin(sparse / "cameras.bin", cams)
    write_images_bin(sparse / "images.bin", imgs)
    write_points3d_bin(sparse / "points3D.bin", sim.apply(points) if len(points) else points, colors)
    return names


# --------------------------------------------------------------------------- the import step


def fuse_depth_mesh(paths: ScenePaths, frames: list[PosedFrame], flip: np.ndarray, depth_scale: float,
                    max_views: int = 1200) -> tuple[Path, dict]:
    """Fuse the export's depth maps into raw/lidar-fused.ply (capture frame, metres)."""
    from .fusion import DepthView, fuse

    usable = [f for f in frames if f.depth is not None]
    usable = usable[:: max(1, int(np.ceil(len(usable) / max_views)))]

    def view(i: int):
        f = usable[i]
        d = load_depth(f, depth_scale)
        if d is None or not (d > 0).any():
            return None
        return DepthView(d, depth_intrinsics(f.K, f.width, f.height, d.shape[1], d.shape[0]), f.c2w @ flip)

    mesh, info = fuse(view, len(usable))
    if len(mesh.faces) < 1000:
        raise ToolError("couldn't build a mesh from the depth maps (too little LiDAR depth) - scan more slowly, "
                        "closer to the surfaces")
    paths.raw.mkdir(parents=True, exist_ok=True)
    out = paths.raw / FUSED_MESH
    mesh.export(out)
    log.ok(f"{info['triangles']:,} triangles from {info['views']} depth maps ({info['voxel_m'] * 100:.1f} cm voxels)")
    return out, info


ARKIT_FORMATS = ("Stray Scanner", "3d Scanner App")  # world frame +Y up, aligned with gravity


def correct_tracking_drift(depth_frames: list[PosedFrame], flip: np.ndarray, depth_scale: float,
                           up: np.ndarray | None = None) -> tuple[list[PosedFrame], dict]:
    """Copies of the depth frames re-aligned over time (drift.py), for building the mesh.

    Only the mesh uses them. The photos keep the phone's own poses: those are what the photos agree
    with (ARKit tracks the camera from the images themselves), and on a real scan, training on
    depth-corrected poses made the splat fall apart. What the depth disagreement between passes
    holds is partly the phone's drift and partly the LiDAR's own distance error, which moving the
    cameras would only hide.
    """
    import copy

    from .drift import correct_drift

    usable = [f for f in depth_frames if f.depth is not None]

    def view(i: int):
        f = usable[i]
        d = load_depth(f, depth_scale)
        if d is None or not (d > 0).any():
            return None
        return d, depth_intrinsics(f.K, f.width, f.height, d.shape[1], d.shape[0]), f.c2w @ flip

    corrections, info = correct_drift(view, len(usable), up=up)
    out = []
    for f, M in zip(usable, corrections):
        g = copy.copy(f)
        g.c2w = M @ f.c2w  # corrections act in the world frame, so this holds for either axis convention
        out.append(g)
    return out, info


def import_capture(paths: ScenePaths, source: Path | None, mesh: Path | None = None, *,
                   max_frames: int = 600, up: str = "auto", units: str = "auto", correct_drift: bool = True) -> dict:
    from . import meshprep

    if source is not None:
        log.step("Copying the capture into the project")
        stage(source, paths.capture_raw)
    if not paths.capture_raw.exists():
        raise ToolError(f"no capture in {paths.capture_raw} - pass the export folder or .zip")
    root = find_capture_root(paths.capture_raw)
    if root is None:
        raise ToolError("no posed capture found: expected a Stray Scanner export (odometry.csv + rgb.mp4), "
                        "frame_*.json files (3d Scanner App, All Data) or a transforms.json")

    log.step(f"Reading {root.relative_to(paths.root)}")
    from .stray import is_stray, read_stray

    if is_stray(root):
        cap = read_stray(root, paths.capture_raw / "_frames")
    else:
        cap = read_capture(root)
    log.info(f"{cap.format}: {len(cap.frames)} frames, poses stored {cap.layout}")

    if mesh is not None:
        mesh = mesh.expanduser().resolve()
        if not mesh.exists():
            raise ToolError(f"mesh not found: {mesh}")
        paths.raw.mkdir(parents=True, exist_ok=True)
        dest = paths.raw / mesh.name
        if dest.resolve() != mesh:
            shutil.copy2(mesh, dest)
        mesh = dest
    else:
        mesh = find_mesh(paths.capture_raw) or find_mesh(paths.raw)
    all_depth = cap.depth_frames or cap.frames
    if mesh is None and not any(f.depth is not None for f in all_depth):
        raise ToolError("no LiDAR mesh and no depth found. Export the same scan as OBJ (or GLB) too, and pick it "
                        "as the mesh - measurements are taken on it")

    with_depth = [i for i, f in enumerate(cap.frames) if f.depth is not None]
    probe_frames = [f for f in all_depth if f.depth is not None]
    probe_frames = probe_frames[:: max(1, len(probe_frames) // 12)][:12]
    cap.depth_scale = guess_depth_scale([load_raw_depth(f.depth) for f in probe_frames], cap.depth_scale)
    log.step("Checking the camera poses against the LiDAR depth")
    depths: list[np.ndarray | None] = [None] * len(cap.frames)
    check_idx = with_depth[:: max(1, len(with_depth) // 400)]
    for i in check_idx:
        depths[i] = load_depth(cap.frames[i], cap.depth_scale)
    sub = PosedCapture(cap.format, cap.root, [cap.frames[i] for i in check_idx], cap.layout, cap.depth_scale)
    axes, scores = detect_axes(sub, [depths[i] for i in check_idx]) if check_idx else ("opengl", {})
    flip = AXES[axes]
    agree = scores.get(axes, {}).get("median_error_m")
    if agree is not None and np.isfinite(agree):
        log.info(f"camera axes {axes}; photos agree on depth to {agree * 100:.1f} cm (median)")
        if agree > 0.05:
            cap.notes.append(f"the photos disagree on depth by {agree * 100:.0f} cm - the phone's tracking may "
                             "have drifted; keep scans slower and shorter")
    cap.notes += sub.notes

    fused = None
    drift_info = None
    if mesh is None:
        if correct_drift:
            log.step("Correcting the phone's tracking drift (for the mesh)")
            # heading turns need the world's up: ARKit's is +Y; elsewhere only the position is corrected
            fuse_frames, drift_info = correct_tracking_drift(
                all_depth, flip, cap.depth_scale, up=np.array([0.0, 1.0, 0.0]) if cap.format in ARKIT_FORMATS else None)
        else:
            fuse_frames = all_depth
        log.step("Building the LiDAR mesh from the depth maps")
        mesh, fused = fuse_depth_mesh(paths, fuse_frames, flip, cap.depth_scale)
        up, units = ("+y" if up == "auto" else up), ("m" if units == "auto" else units)

    log.step(f"Bringing the mesh into the world frame ({mesh.name})")
    world_mesh, info = meshprep.build_world_mesh(paths, mesh, up=up, units=units)
    mesh_pts, mesh_normals = meshprep.sample_surface(world_mesh, 200_000)

    log.step("Choosing frames")
    idx = select_frames(cap.frames, flip, max_frames=max_frames)
    if len(idx) < 20:
        raise ToolError(f"only {len(idx)} usable frames - record more slowly, or move around more")
    log.info(f"{len(idx)} of {len(cap.frames)} frames kept (sharp, each a new viewpoint)")
    for i in idx:
        if depths[i] is None:
            depths[i] = load_depth(cap.frames[i], cap.depth_scale)

    log.step("LiDAR points for the splat to start from")
    pts, cols = depth_cloud(cap, idx, depths, flip)
    log.info(f"{len(pts):,} points")
    if len(pts) < 1000:
        raise ToolError("the export has (almost) no LiDAR depth - turn on depth / All Data when exporting")

    log.step("Registering the photos to the mesh")
    world_from_capture, reg = register(pts, mesh_pts, mesh_normals, info.transform)
    cap.notes += reg["notes"]
    passes = (drift_info or {}).get("passes_after_mm")
    if passes is not None and passes > 8:  # a good correction leaves 2-3 mm (median of matched surfaces)
        cap.notes.append(f"even after correcting the phone's tracking drift, surfaces seen on different passes disagree "
                         f"by about {passes / 10:.1f} cm, so measurements may be off by that much. Scan slower, standing "
                         "up, and walk one loop around the room")
    elif fused is not None and drift_info is None and reg["rmse_m"] > 0.015:
        # mesh built from the same readings with the poses as recorded: a large residual means the passes disagree
        cap.notes.append(f"LiDAR readings from different moments of the scan disagree by about "
                         f"{reg['rmse_m'] * 200:.0f} cm (the phone's tracking drifted), so measurements may be off "
                         "by that much. Import again without --keep-poses to correct it")
    (log.ok if reg["fitness"] >= 0.6 else log.warn)(
        f"{reg['method']}: {reg['fitness']:.0%} of LiDAR points within 3 cm of the mesh surface "
        f"(rms {reg['rmse_m'] * 1000:.1f} mm)")

    log.step("Writing the training dataset")
    names = write_dataset(paths, cap, idx, flip, world_from_capture, pts, cols)
    summary = {
        "format": cap.format, "source": str(root), "mesh": str(mesh), "frames_total": len(cap.frames),
        "frames_used": len(names), "layout": cap.layout, "axes": axes, "depth_scale": cap.depth_scale,
        "axis_check": {k: {kk: (round(vv, 4) if isinstance(vv, float) and np.isfinite(vv) else vv)
                           for kk, vv in v.items()} for k, v in scores.items()},
        "registration": {k: v for k, v in reg.items() if k != "notes"},
        "world_from_capture": world_from_capture.to_json(), "points": int(len(pts)), "mesh_fused": fused,
        "drift": drift_info,
        "notes": cap.notes, "dataset": str(paths.posed),
    }
    paths.posed_summary.write_text(json.dumps(summary, indent=2, default=float), encoding="utf-8")
    for n in cap.notes:
        log.warn(n)
    log.ok(f"dataset ready: {paths.posed} ({len(names)} photos, world frame, metres)")
    return summary
