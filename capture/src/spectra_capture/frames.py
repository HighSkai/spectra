"""Video walkthrough(s) -> sharp, evenly spaced frames for COLMAP.

ffmpeg oversamples each video (default 6 fps), then the sharpest frame of every
`keep_every` consecutive candidates is kept (variance of the Laplacian), and
frames far blurrier than their neighbours are dropped. With the defaults that
is ~2 frames per second of walking, which suits a slow, steady walkthrough.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from . import log
from .tools import ToolError, capture_output, run, which


def find_ffmpeg() -> str:
    exe = which("ffmpeg", env="SPECTRA_FFMPEG")
    if not exe:
        raise ToolError("ffmpeg not found - install it (winget install Gyan.FFmpeg) or set SPECTRA_FFMPEG")
    return exe


def sharpness(path: Path, size: int = 640) -> float:
    with Image.open(path) as im:
        im.draft("L", (size, size))
        im = im.convert("L")
        im.thumbnail((size, size))
        a = np.asarray(im, dtype=np.float32)
    lap = (a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:]) - 4.0 * a[1:-1, 1:-1]
    return float(lap.var())


def probe_duration(video: Path) -> float | None:
    ffprobe = which("ffprobe", env="SPECTRA_FFPROBE")
    if not ffprobe:
        return None
    rc, out = capture_output([ffprobe, "-v", "error", "-show_entries", "format=duration",
                              "-of", "default=noprint_wrappers=1:nokey=1", str(video)])
    try:
        return float(out.strip().splitlines()[0]) if rc == 0 else None
    except (ValueError, IndexError):
        return None


def _local_median(x: np.ndarray, radius: int = 4) -> np.ndarray:
    out = np.empty_like(x)
    for i in range(len(x)):
        out[i] = np.median(x[max(0, i - radius): i + radius + 1])
    return out


def extract_frames(videos: list[Path], images_dir: Path, candidates_dir: Path, *, fps: float = 6.0,
                   keep_every: int = 3, max_size: int = 1600, min_sharpness_ratio: float = 0.35,
                   keep_candidates: bool = False, dry_run: bool = False) -> dict:
    ffmpeg = find_ffmpeg()
    for v in videos:
        if not v.exists():
            raise FileNotFoundError(v)
    if not dry_run:
        shutil.rmtree(candidates_dir, ignore_errors=True)
        candidates_dir.mkdir(parents=True)
        images_dir.mkdir(parents=True, exist_ok=True)
        old = list(images_dir.glob("*.jpg"))
        if old:
            log.warn(f"replacing {len(old)} existing frames in {images_dir}")
            for f in old:
                f.unlink()

    scale = (f"scale='if(gte(iw,ih),min(iw,{max_size}),-2)':'if(gte(iw,ih),-2,min(ih,{max_size}))'"
             ":flags=lanczos")
    summary = {"settings": {"fps": fps, "keep_every": keep_every, "max_size": max_size,
                            "min_sharpness_ratio": min_sharpness_ratio}, "videos": [], "total": 0,
               "mixed_sizes": False}
    ref_landscape: bool | None = None
    sizes: set[tuple[int, int]] = set()
    for vi, video in enumerate(videos):
        vdir = candidates_dir / f"v{vi:02d}"
        dur = probe_duration(video)
        log.info(f"{video.name}: {dur:.0f} s" if dur else video.name)
        if not dry_run:
            vdir.mkdir()
        run([ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(video),
             "-vf", f"fps={fps},{scale}", "-q:v", "2", str(vdir / "%06d.jpg")], dry_run=dry_run)
        if dry_run:
            continue
        frames = sorted(vdir.glob("*.jpg"))
        if not frames:
            raise ToolError(f"ffmpeg produced no frames for {video}")
        scores = np.array([sharpness(f) for f in frames])
        picks = [s + int(np.argmax(scores[s:s + keep_every])) for s in range(0, len(frames), keep_every)]
        ps = scores[picks]
        med = _local_median(ps)
        good = [p for p, sc, m in zip(picks, ps, med) if sc >= min_sharpness_ratio * m]
        with Image.open(frames[0]) as im:
            size = im.size
        landscape = size[0] >= size[1]
        if ref_landscape is None:
            ref_landscape = landscape
        # Same phone, other orientation: rotating the frames keeps one shared camera model for
        # COLMAP (orientation doesn't matter to structure-from-motion).
        rotate = landscape != ref_landscape
        for n, p in enumerate(good):
            dst = images_dir / f"{vi:02d}_{n:05d}.jpg"
            if rotate:
                with Image.open(frames[p]) as im:
                    im.transpose(Image.Transpose.ROTATE_270).save(dst, quality=95)
            else:
                shutil.copy2(frames[p], dst)
        final = (size[1], size[0]) if rotate else size
        sizes.add(final)
        summary["videos"].append({
            "file": str(video), "duration_s": dur, "candidates": len(frames), "kept": len(good),
            "dropped_blurry": len(picks) - len(good), "size": list(final), "rotated": rotate,
            "sharpness_median": float(np.median(scores)),
        })
        summary["total"] += len(good)
        log.ok(f"{video.name}: kept {len(good)} of {len(frames)} candidates "
               f"({len(picks) - len(good)} dropped as blurry), {final[0]}x{final[1]}"
               + (" (rotated to match the first video)" if rotate else ""))
    if len(sizes) > 1:
        summary["mixed_sizes"] = True
        log.warn(f"videos have different resolutions {sorted(sizes)}; COLMAP will estimate one camera "
                 "per image, which is less accurate - record all clips with the same camera settings")
    if not dry_run and not keep_candidates:
        shutil.rmtree(candidates_dir, ignore_errors=True)
    return summary


def write_summary(path: Path, summary: dict) -> None:
    path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
