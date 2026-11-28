"""Camera poses with COLMAP: features -> matching -> mapping -> undistortion.

Option names changed between COLMAP releases (e.g. SiftExtraction.use_gpu became
FeatureExtraction.use_gpu), so each command's --help is read first and the
spelling the installed version understands is used.
"""

from __future__ import annotations

import json
import re
import shutil
import struct
from pathlib import Path

from . import log
from .paths import ScenePaths
from .tools import ToolError, capture_output, run, which

_OPT = re.compile(r"--([A-Za-z_]+\.[A-Za-z_]+)")


def find_colmap(explicit: str | None = None) -> str | None:
    if explicit:
        return explicit
    return which("colmap", "colmap.exe", "COLMAP.bat", env="SPECTRA_COLMAP")


class OptionTable:
    def __init__(self, exe: str | None) -> None:
        self.exe = exe
        self.cache: dict[str, set[str]] = {}

    def options(self, command: str) -> set[str]:
        if command not in self.cache:
            opts: set[str] = set()
            if self.exe:
                _, out = capture_output([self.exe, command, "-h"])
                opts = set(_OPT.findall(out))
            self.cache[command] = opts
        return self.cache[command]

    def pick(self, command: str, *names: str) -> str | None:
        """First spelling the installed COLMAP accepts; the last name if help could not be read."""
        opts = self.options(command)
        if not opts:
            return names[-1]
        for n in names:
            if n in opts:
                return n
        return None

    def flag(self, command: str, value, *names: str) -> list[str]:
        name = self.pick(command, *names)
        if name is None:
            log.warn(f"COLMAP {command} has none of {names}; skipping")
            return []
        return [f"--{name}", str(value)]


def model_image_count(model_dir: Path) -> int:
    b = model_dir / "images.bin"
    if b.exists():
        with open(b, "rb") as f:
            return struct.unpack("<Q", f.read(8))[0]
    t = model_dir / "images.txt"
    if t.exists():
        lines = [ln for ln in t.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
        return len(lines) // 2
    return 0


def run_colmap(paths: ScenePaths, *, colmap: str | None = None, matcher: str = "auto",
               vocab_tree: Path | None = None, mapper: str = "colmap", glomap: str | None = None,
               use_gpu: bool = True, camera_model: str = "OPENCV", overlap: int = 20,
               fresh: bool = False, dry_run: bool = False) -> dict:
    exe = find_colmap(colmap)
    if not exe and not dry_run:
        raise ToolError("COLMAP not found. Download the CUDA build for Windows from "
                        "https://github.com/colmap/colmap/releases, unzip it, and either add the folder "
                        "to PATH or set SPECTRA_COLMAP to its COLMAP.bat")
    exe = exe or "colmap"
    images = paths.frames_images
    n_images = len(list(images.glob("*.jpg"))) + len(list(images.glob("*.png"))) if images.exists() else 0
    if n_images == 0 and not dry_run:
        raise ToolError(f"no frames in {images} - run `spectra-capture frames` first")
    if matcher == "auto":
        matcher = "exhaustive" if n_images <= 300 else ("vocab" if vocab_tree else "sequential")
    if matcher == "vocab" and not vocab_tree:
        raise ToolError("--matcher vocab needs --vocab-tree (download a vocabulary tree from the COLMAP site)")

    if fresh and not dry_run:
        for p in (paths.colmap_db, paths.colmap_sparse, paths.colmap_undistorted):
            if p.is_dir():
                shutil.rmtree(p)
            elif p.exists():
                p.unlink()
    if not dry_run:
        paths.colmap.mkdir(parents=True, exist_ok=True)
        paths.colmap_sparse.mkdir(parents=True, exist_ok=True)
        if paths.colmap_db.exists():
            log.warn("database.db already exists - reusing it (pass --fresh to start over)")
    logp = paths.colmap / "colmap.log"
    opts = OptionTable(exe if not dry_run else find_colmap(colmap))
    gpu = 1 if use_gpu else 0
    common = dict(log_path=None if dry_run else logp, dry_run=dry_run)

    single = "1"
    if paths.frames_selection.exists():
        if json.loads(paths.frames_selection.read_text(encoding="utf-8")).get("mixed_sizes"):
            log.warn("frames come from videos with different resolutions; using one camera per image")
            single = "0"
    log.step(f"COLMAP feature extraction ({n_images} images, camera model {camera_model})")
    run([exe, "feature_extractor", "--database_path", paths.colmap_db, "--image_path", images,
         "--ImageReader.single_camera", single, "--ImageReader.camera_model", camera_model,
         *opts.flag("feature_extractor", gpu, "FeatureExtraction.use_gpu", "SiftExtraction.use_gpu")],
        **common)

    log.step(f"COLMAP {matcher} matching")
    mgpu = ("FeatureMatching.use_gpu", "SiftMatching.use_gpu")
    if matcher == "exhaustive":
        run([exe, "exhaustive_matcher", "--database_path", paths.colmap_db,
             *opts.flag("exhaustive_matcher", gpu, *mgpu)], **common)
    elif matcher == "sequential":
        cmd = [exe, "sequential_matcher", "--database_path", paths.colmap_db,
               *opts.flag("sequential_matcher", gpu, *mgpu),
               *opts.flag("sequential_matcher", overlap, "SequentialMatching.overlap"),
               *opts.flag("sequential_matcher", 1, "SequentialMatching.quadratic_overlap")]
        if vocab_tree:
            cmd += [*opts.flag("sequential_matcher", 1, "SequentialMatching.loop_detection"),
                    *opts.flag("sequential_matcher", vocab_tree, "SequentialMatching.vocab_tree_path")]
        run(cmd, **common)
    elif matcher == "vocab":
        run([exe, "vocab_tree_matcher", "--database_path", paths.colmap_db,
             *opts.flag("vocab_tree_matcher", gpu, *mgpu),
             *opts.flag("vocab_tree_matcher", vocab_tree, "VocabTreeMatching.vocab_tree_path")], **common)
    else:
        raise ValueError(f"unknown matcher {matcher}")

    log.step(f"Sparse reconstruction ({mapper})")
    if mapper == "glomap":
        gexe = glomap or which("glomap", "glomap.exe", env="SPECTRA_GLOMAP")
        if not gexe and not dry_run:
            raise ToolError("glomap not found (https://github.com/colmap/glomap/releases) - or use --mapper colmap")
        run([gexe or "glomap", "mapper", "--database_path", paths.colmap_db, "--image_path", images,
             "--output_path", paths.colmap_sparse], **common)
    else:
        tol = opts.flag("mapper", "0.000001", "Mapper.ba_global_function_tolerance") \
            if opts.pick("mapper", "Mapper.ba_global_function_tolerance") else []
        run([exe, "mapper", "--database_path", paths.colmap_db, "--image_path", images,
             "--output_path", paths.colmap_sparse, *tol], **common)

    if dry_run:
        best, best_n, models = paths.colmap_sparse / "0", 0, {}
    else:
        models = {d.name: model_image_count(d) for d in sorted(paths.colmap_sparse.iterdir()) if d.is_dir()}
        if not models or max(models.values()) == 0:
            raise ToolError("COLMAP registered no images - the video probably lacks overlap or texture")
        best_name = max(models, key=models.get)
        best, best_n = paths.colmap_sparse / best_name, models[best_name]
        if len(models) > 1:
            log.warn(f"COLMAP split the scene into {len(models)} models {models}; using '{best_name}'. "
                     "Walk more slowly through doorways, or retry with --matcher exhaustive")
        ratio = best_n / max(n_images, 1)
        (log.ok if ratio >= 0.8 else log.warn)(f"registered {best_n}/{n_images} images ({ratio:.0%})")

    log.step("Undistorting images for training")
    if not dry_run and paths.colmap_undistorted.exists():
        shutil.rmtree(paths.colmap_undistorted)
    run([exe, "image_undistorter", "--image_path", images, "--input_path", best,
         "--output_path", paths.colmap_undistorted, "--output_type", "COLMAP"], **common)

    summary = {"images": n_images, "registered": best_n, "models": models, "model": best.name,
               "matcher": matcher, "mapper": mapper, "camera_model": camera_model,
               "dataset": str(paths.colmap_undistorted)}
    if not dry_run:
        paths.colmap_summary.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary
