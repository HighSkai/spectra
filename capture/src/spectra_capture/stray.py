"""Stray Scanner exports (a free, open-source iOS app: https://github.com/strayrobots/scanner).

  rgb.mp4            the camera video (HEVC, 1920 x 1440 landscape, about 60 fps)
  depth/000000.png   LiDAR depth per video frame (16-bit millimetres, 256 x 192)
  confidence/...     LiDAR confidence per frame (0 low, 1 medium, 2 high)
  odometry.csv       timestamp, frame, x, y, z, qx, qy, qz, qw[, fx, fy, cx, cy, ...]: ARKit's camera
                     pose for each frame (camera to world, metres, +Y up), with that frame's intrinsics
  camera_matrix.csv  3x3 intrinsics of the video (used when odometry.csv has none)
  imu.csv            not used

There are no photos and no mesh. The video is decoded once with PyAV: frames are kept when the
phone has moved or turned enough since the last one, and of the frames in between the sharpest
wins. The mesh is built from the depth maps (fusion.py), in import_capture.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np

from . import log
from .posed import MAX_LONG_SIDE, PosedCapture, PosedFrame
from .tools import ToolError

REQUIRED = ("frame", "x", "y", "z", "qx", "qy", "qz", "qw")


def is_stray(folder: Path) -> bool:
    return (folder / "odometry.csv").is_file() and (folder / "rgb.mp4").is_file()


def quat_to_matrix(qx: float, qy: float, qz: float, qw: float) -> np.ndarray:
    q = np.array([qw, qx, qy, qz], dtype=np.float64)
    q /= np.linalg.norm(q)
    w, x, y, z = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def read_odometry(path: Path) -> dict[int, tuple[np.ndarray, np.ndarray | None]]:
    """frame -> (4x4 camera-to-world as stored, 3x3 intrinsics of that frame or None)."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines:
        raise ToolError(f"{path.name} is empty")
    head = [h.strip().lower() for h in lines[0].split(",")]
    if not all(k in head for k in REQUIRED):
        raise ToolError(f"{path.name}: expected the columns {', '.join(REQUIRED)}")
    col = {k: head.index(k) for k in head if k}
    has_k = all(k in col for k in ("fx", "fy", "cx", "cy"))
    out = {}
    for line in lines[1:]:
        parts = [p.strip() for p in line.split(",")]
        try:
            n = int(float(parts[col["frame"]]))
            t = [float(parts[col[k]]) for k in ("x", "y", "z")]
            q = [float(parts[col[k]]) for k in ("qx", "qy", "qz", "qw")]
        except (ValueError, IndexError):
            continue
        if not np.all(np.isfinite(t + q)) or np.linalg.norm(q) < 0.5:
            continue
        c2w = np.eye(4)
        c2w[:3, :3] = quat_to_matrix(*q)
        c2w[:3, 3] = t
        K = None
        if has_k:
            try:
                fx, fy, cx, cy = (float(parts[col[k]]) for k in ("fx", "fy", "cx", "cy"))
                K = np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1.0]])
            except (ValueError, IndexError):
                K = None
        out[n] = (c2w, K)
    if not out:
        raise ToolError(f"{path.name}: no readable poses")
    return out


def rotation_deg(a: np.ndarray, b: np.ndarray) -> float:
    c = (np.trace(a[:3, :3].T @ b[:3, :3]) - 1) / 2
    return float(np.degrees(np.arccos(np.clip(c, -1.0, 1.0))))


LUMA_FIRST = {"yuv420p", "yuvj420p", "yuv422p", "yuvj422p", "yuv444p", "yuvj444p", "nv12", "gray"}


def _laplacian_var(gray: np.ndarray) -> float:
    a = gray.astype(np.float32)
    lap = (a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:]) - 4.0 * a[1:-1, 1:-1]
    return float(lap.var())


def read_stray(root: Path, frames_dir: Path, *, step_m: float = 0.03, step_deg: float = 3.0,
               long_side: int = MAX_LONG_SIDE) -> PosedCapture:
    """Read a Stray Scanner export, writing the chosen video frames as JPEGs into frames_dir."""
    try:
        import av
        from av.video.reformatter import VideoReformatter
    except ImportError as exc:  # pragma: no cover - a dependency of the package
        raise ToolError("PyAV is missing (pip install av); it decodes Stray Scanner's video") from exc

    odo = read_odometry(root / "odometry.csv")
    k_file = None
    if (root / "camera_matrix.csv").is_file():
        k_file = np.loadtxt(root / "camera_matrix.csv", delimiter=",").reshape(3, 3)
    depth_dir, conf_dir = root / "depth", root / "confidence"

    def depth_of(n: int) -> tuple[Path | None, Path | None]:
        d = next((depth_dir / f"{n:06d}{e}" for e in (".png", ".npy") if (depth_dir / f"{n:06d}{e}").is_file()), None)
        c = conf_dir / f"{n:06d}.png"
        return d, (c if c.is_file() else None)

    with av.open(str(root / "rgb.mp4")) as container:
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        W, H = stream.codec_context.width, stream.codec_context.height
        scale = min(1.0, long_side / max(W, H))
        w, h = round(W * scale), round(H * scale)

        def K_of(n: int) -> np.ndarray:
            K = odo[n][1] if odo[n][1] is not None else k_file
            if K is None:
                raise ToolError("no camera intrinsics: odometry.csv has no fx/fy/cx/cy and camera_matrix.csv is missing")
            return K

        def scaled(K: np.ndarray) -> np.ndarray:
            K = K.copy()
            sx, sy = w / W, h / H
            K[0, 0] *= sx
            K[1, 1] *= sy
            K[0, 2] = (K[0, 2] + 0.5) * sx - 0.5
            K[1, 2] = (K[1, 2] + 0.5) * sy - 0.5
            return K

        # every frame with depth, for building the mesh (no image needed)
        depth_frames = []
        for n in sorted(odo):
            d, c = depth_of(n)
            if d is not None:
                depth_frames.append(PosedFrame(f"{n:06d}", frames_dir / f"{n:06d}.jpg", K_of(n), W, H, odo[n][0], d, c))
        if not depth_frames:
            raise ToolError("the export has no depth/ frames - record with the LiDAR depth turned on")

        if frames_dir.exists():
            shutil.rmtree(frames_dir)
        frames_dir.mkdir(parents=True)
        kept: list[int] = []
        best = None          # (sharpness, frame number, av.VideoFrame) in the current stretch
        last = None          # pose of the last frame kept
        decoded = 0

        # one scaler per conversion: switching a shared one rebuilds its (slow) Lanczos filter every time
        to_rgb, to_gray = VideoReformatter(), VideoReformatter()

        def save(n: int, vf) -> None:
            to_rgb.reformat(vf, width=w, height=h, format="rgb24", interpolation="LANCZOS").to_image().save(
                frames_dir / f"{n:06d}.jpg", quality=92)
            kept.append(n)

        def luma(vf) -> np.ndarray:
            """A ~320 px wide brightness image for judging sharpness (straight from the Y plane when possible)."""
            if vf.format.name in LUMA_FIRST:
                pl = vf.planes[0]
                a = np.frombuffer(pl, np.uint8).reshape(-1, pl.line_size)[:vf.height, :vf.width]
                step = max(1, vf.width // 320)
                return a[::step, ::step]
            return to_gray.reformat(vf, width=320, height=round(320 * vf.height / vf.width), format="gray").to_ndarray()

        total = stream.frames or len(odo)
        shown = -1
        for n, vf in enumerate(container.decode(stream)):
            decoded += 1
            pct = min(100, int(100 * decoded / max(total, 1)))
            if pct >= shown + 5:
                print(f"    reading video {pct:3d}%|", flush=True)  # read by the app's progress bar
                shown = pct
            if n not in odo:
                continue
            s = _laplacian_var(luma(vf))
            pose = odo[n][0]
            if last is None:
                save(n, vf)
                last = pose
                continue
            if best is None or s > best[0]:
                best = (s, n, vf)
            moved = float(np.linalg.norm(pose[:3, 3] - last[:3, 3]))
            if moved >= step_m or rotation_deg(pose, last) >= step_deg:
                save(best[1], best[2])
                last = odo[best[1]][0]
                best = None
        if best is not None:
            save(best[1], best[2])

    notes = []
    missing = len(odo) - min(decoded, len(odo))
    if decoded and abs(decoded - len(odo)) > 10:
        notes.append(f"the video has {decoded} frames but odometry.csv has {len(odo)} poses; "
                     "frames without a pose were skipped")
    if missing > 10:
        log.warn(f"{missing} poses have no video frame")
    frames = [PosedFrame(f"{n:06d}", frames_dir / f"{n:06d}.jpg", scaled(K_of(n)), w, h, odo[n][0], *depth_of(n))
              for n in kept]
    log.info(f"video {W} x {H}, {decoded} frames; {len(frames)} kept as photos ({w} x {h}), "
             f"{len(depth_frames)} with LiDAR depth")
    cap = PosedCapture("Stray Scanner", root, frames, "quaternion", depth_scale=0.001, notes=notes)
    cap.depth_frames = depth_frames
    return cap
