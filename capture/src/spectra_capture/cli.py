"""spectra-capture: the processing pipeline behind the Spectra app (also usable on its own).

Posed capture (recommended):  import -> train -> align --check -> web
Mesh + video:                 mesh -> frames -> colmap -> train -> align --auto -> web
Mesh only (measuring, no splat):  mesh -> web
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np

from . import __version__, log
from .paths import ScenePaths, resolve_scene
from .tools import ToolError


# --------------------------------------------------------------------------- commands


def cmd_frames(args, paths: ScenePaths) -> None:
    from .frames import extract_frames, write_summary

    videos = [Path(v) if Path(v).is_absolute() or Path(v).exists() else paths.root / v for v in args.video]
    log.step(f"Extracting frames from {len(videos)} video(s)")
    summary = extract_frames(videos, paths.frames_images, paths.frames_candidates, fps=args.fps,
                             keep_every=args.keep_every, max_size=args.max_size,
                             min_sharpness_ratio=args.min_sharpness, keep_candidates=args.keep_candidates,
                             dry_run=args.dry_run)
    if args.dry_run:
        return
    write_summary(paths.frames_selection, summary)
    total = summary["total"]
    log.ok(f"{total} frames in {paths.frames_images}")
    if total < 80:
        log.warn("fewer than 80 frames - COLMAP may struggle; raise --fps or record more slowly")
    if total > 900:
        log.warn("more than 900 frames - matching gets slow; consider --keep-every 4")


def cmd_colmap(args, paths: ScenePaths) -> None:
    from .colmap import run_colmap

    s = run_colmap(paths, colmap=args.colmap, matcher=args.matcher,
                   vocab_tree=Path(args.vocab_tree) if args.vocab_tree else None, mapper=args.mapper,
                   glomap=args.glomap, use_gpu=not args.no_gpu, camera_model=args.camera_model,
                   overlap=args.overlap, fresh=args.fresh, dry_run=args.dry_run)
    if not args.dry_run:
        log.ok(f"training dataset ready: {s['dataset']}")


def cmd_import(args, paths: ScenePaths) -> None:
    from .posed import import_capture

    import_capture(paths, Path(args.input) if args.input else None, Path(args.mesh) if args.mesh else None,
                   max_frames=args.max_frames, up=args.up, units=args.units, correct_drift=not args.keep_poses)


def cmd_demo_capture(args, paths: ScenePaths) -> None:
    from .synth import make_posed_export

    out = Path(args.output) if args.output else paths.root / "demo-export"
    log.step(f"Writing a synthetic phone export of the demo house to {out}")
    info = make_posed_export(out, frames=args.frames, size=(args.width, args.width * 3 // 4))
    log.ok(f"{info['frames']} frames + export.obj; import it with: spectra-capture import --scene NAME "
           f"--input {out}")


def cmd_train(args, paths: ScenePaths) -> None:
    from .train import train

    train(paths, preset=args.preset, python=Path(args.python) if args.python else None,
          gsplat_dir=Path(args.gsplat_dir) if args.gsplat_dir else None, cap_max=args.cap_max,
          sh_degree=args.sh_degree, max_steps=args.steps, viewer=args.viewer, extra=args.extra,
          source=args.source, dry_run=args.dry_run, data_factor=args.data_factor)


def cmd_mesh(args, paths: ScenePaths) -> None:
    from . import meshprep

    src = Path(args.input)
    if not src.exists() and (paths.root / args.input).exists():
        src = paths.root / args.input
    if not src.exists():
        raise ToolError(f"mesh not found: {src}")
    if src.resolve().parent != paths.raw.resolve():  # keep the project self-contained
        paths.raw.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, paths.raw / src.name)
        src = paths.raw / src.name
    meshprep.build_world_mesh(paths, src, up=args.up, units=args.units, square=not args.no_square)


def _splat_source(args, paths: ScenePaths) -> Path:
    p = Path(args.splat) if args.splat else paths.train_splat
    if not p.exists():
        raise ToolError(f"splat not found: {p} (train first, or pass --splat path/to/your.ply)")
    return p


def cmd_align(args, paths: ScenePaths) -> None:
    from . import align as A
    from . import meshprep
    from .gaussians import load_gaussians

    splat_path = _splat_source(args, paths)
    log.step(f"Loading splat {splat_path.name}")
    g = load_gaussians(splat_path)
    log.info(f"{len(g):,} splats, SH degree {g.sh_degree}")

    if args.export_picking:
        out = A.write_picking_files(paths.picking, g)
        log.ok(f"picking cloud (splat frame): {out}")
        log.info(f"mesh to pick on (world frame): {paths.world_mesh_ply}")
        log.info(f"fill in {paths.picking / 'points.template.json'} and save it as {paths.points}")
        return

    if not paths.world_mesh_glb.exists():
        raise ToolError("no world mesh - run `spectra-capture mesh` first")
    mesh = meshprep.load_mesh(paths.world_mesh_glb)
    mesh_pts, mesh_normals = meshprep.sample_surface(mesh, 200_000)

    points_file = None
    if args.points or (not args.auto and paths.points.exists()):
        points_file = Path(args.points) if args.points else paths.points
    if points_file is None and not args.auto and not args.check:
        raise ToolError(f"choose --auto, or pick point pairs (--export-picking) and save {paths.points}")

    mode = "point pairs" if points_file else ("automatic" if args.auto else "check current frame")
    log.step(f"Aligning splat -> world ({mode})")
    t0 = time.time()
    res = A.align(g, mesh_pts, mesh_normals, points_file=points_file, auto=args.auto and not points_file,
                  refine=not args.no_icp)
    log.info(f"done in {time.time() - t0:.1f} s")
    for n in res.notes:
        log.warn(n)
    msg = (f"{res.method}: scale {res.sim.s:.4f}, {res.fitness:.0%} of splat points within 5 cm "
           f"(rmse {res.rmse * 100:.1f} cm); {res.coverage:.0%} of the mesh has splats within 15 cm")
    {"good": log.ok, "check": log.warn, "poor": log.error}[res.verdict](msg)
    if res.verdict == "poor":
        log.warn("the fit looks wrong - open align/preview.ply, or pick point pairs (--export-picking)")
    A.write_transform(paths.transform, res, splat_path, paths.world_mesh_glb)
    A.write_preview(paths.preview, mesh_pts, g, res.sim)
    log.ok(f"transform: {paths.transform}")
    log.info(f"visual check: {paths.preview} (grey = mesh, coloured = splat)")


def cmd_web(args, paths: ScenePaths) -> None:
    from .web import WebOptions, build_web, clean_build_dir

    opts = WebOptions(mesh_tris=args.mesh_tris, collision_tris=args.collision_tris,
                      splat_high=args.splat_high, splat_low=args.splat_low, sh_high=args.sh_high,
                      sh_low=args.sh_low, min_opacity=args.min_opacity, max_scale=args.max_scale,
                      crop_margin=-1 if args.no_crop else args.crop_margin, outliers=not args.keep_floaters,
                      decimator=args.decimator, spz_version=args.spz_version,
                      splat=Path(args.splat) if args.splat else None)
    build_web(paths, opts, name=args.name)
    if not args.keep_build:
        clean_build_dir(paths)


def cmd_demo(args, paths: ScenePaths) -> None:
    from . import synth
    from .gaussians import save_gaussians

    log.step(f"Generating a synthetic two-storey house in {paths.root}")
    scene = synth.make_scene(seed=args.seed, splat_count=args.splats)
    paths.raw.mkdir(parents=True, exist_ok=True)
    paths.train.mkdir(parents=True, exist_ok=True)
    raw = paths.raw / "lidar_demo.ply"
    scene.raw_mesh.export(str(raw))
    save_gaussians(paths.train_splat, scene.splat)
    (paths.raw / "ground_truth.json").write_text(json.dumps(
        {"raw_from_world": scene.raw_from_world.to_json(),
         "true_world_from_splat": scene.world_from_splat.to_json()}, indent=2), encoding="utf-8")
    log.ok(f"LiDAR-style mesh (Z-up, centimetres, rotated): {raw}")
    log.ok(f"splat in an arbitrary SfM-style frame ({len(scene.splat):,} splats): {paths.train_splat}")
    name = args.scene
    log.info("next: spectra-capture mesh  --scene %s --input raw/lidar_demo.ply" % name)
    log.info("      spectra-capture align --scene %s --auto" % name)
    log.info("      spectra-capture web   --scene %s" % name)


def cmd_status(args, paths: ScenePaths) -> None:
    def n_files(d: Path, pat: str) -> int:
        return len(list(d.glob(pat))) if d.exists() else 0

    def read(p: Path) -> dict:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    colmap = read(paths.colmap_summary)
    posed = read(paths.posed_summary)
    rows = [
        ("import", paths.posed_summary.exists(),
         f"{posed.get('frames_used')} photos, {posed.get('format')}" if posed else ""),
        ("frames", n_files(paths.frames_images, "*.jpg") > 0, f"{n_files(paths.frames_images, '*.jpg')} images"),
        ("colmap", (paths.colmap_undistorted / "sparse").exists(),
         f"{colmap['registered']}/{colmap['images']} images registered" if colmap else ""),
        ("train", paths.train_splat.exists(),
         f"{paths.train_splat.stat().st_size / 1e6:.0f} MB" if paths.train_splat.exists() else ""),
        ("mesh", paths.world_info.exists(),
         f"{len(read(paths.world_info).get('floors', []))} floor(s)" if paths.world_info.exists() else ""),
        ("align", paths.transform.exists(), read(paths.transform).get("metrics", {}).get("verdict", "")),
        ("web", paths.manifest.exists(), str(paths.manifest) if paths.manifest.exists() else ""),
    ]
    print(f"scene: {paths.root}")
    for name, done, detail in rows:
        print(f"  [{'x' if done else ' '}] {name:<7} {detail}")


def cmd_patch_gsplat(args, _paths) -> None:
    from .train import patch_gsplat

    gsplat = Path(args.gsplat_dir)
    if not (gsplat / "gsplat").is_dir():
        raise FileNotFoundError(f"not a gsplat checkout: {gsplat}")
    n = patch_gsplat(gsplat)
    log.ok(f"gsplat Windows fixes: {n} edit(s) made" if n else "gsplat Windows fixes already applied")


# --------------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="spectra-capture", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def scene_cmd(name: str, help_: str, dry: bool = False) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help_, description=help_)
        sp.add_argument("--scene", default="home",
                        help="scene name (-> <repo>/scenes/NAME) or a folder path (default: home)")
        if dry:
            sp.add_argument("--dry-run", action="store_true", help="print the commands without running them")
        return sp

    sp = scene_cmd("import", "import a posed phone capture (photos + LiDAR depth + poses) and its mesh")
    sp.add_argument("--input", help="export folder or .zip (3d Scanner App 'All Data', or a transforms.json "
                                    "folder); omit to re-run on what is already in raw/capture")
    sp.add_argument("--mesh", help="the scan's mesh (.obj/.glb/.ply), if it isn't inside the export")
    sp.add_argument("--max-frames", type=int, default=600)
    sp.add_argument("--up", default="auto", help="mesh up axis: auto, +y, -y, +z, -z, +x, -x")
    sp.add_argument("--units", default="auto", help="mesh units: auto, m, cm, mm, in, ft")
    sp.add_argument("--keep-poses", action="store_true",
                    help="use the phone's poses as recorded (no drift correction when building the mesh)")
    sp.set_defaults(func=cmd_import)

    sp = scene_cmd("demo-capture", "write a synthetic phone export of the demo house (for trying import)")
    sp.add_argument("--output", help="folder to write (default <scene>/demo-export)")
    sp.add_argument("--frames", type=int, default=60)
    sp.add_argument("--width", type=int, default=256)
    sp.set_defaults(func=cmd_demo_capture)

    sp = scene_cmd("frames", "extract sharp frames from walkthrough video(s)", dry=True)
    sp.add_argument("--video", action="append", required=True, help="video file (repeatable)")
    sp.add_argument("--fps", type=float, default=6.0, help="candidate frames per second (default 6)")
    sp.add_argument("--keep-every", type=int, default=3, help="keep the sharpest of every N candidates")
    sp.add_argument("--max-size", type=int, default=1600, help="long side in pixels (default 1600)")
    sp.add_argument("--min-sharpness", type=float, default=0.35,
                    help="drop frames below this fraction of the local median sharpness")
    sp.add_argument("--keep-candidates", action="store_true")
    sp.set_defaults(func=cmd_frames)

    sp = scene_cmd("colmap", "estimate camera poses with COLMAP and undistort", dry=True)
    sp.add_argument("--colmap", help="path to colmap.exe / COLMAP.bat (or set SPECTRA_COLMAP)")
    sp.add_argument("--matcher", choices=["auto", "exhaustive", "sequential", "vocab"], default="auto")
    sp.add_argument("--vocab-tree", help="vocabulary tree file for loop detection / vocab matching")
    sp.add_argument("--overlap", type=int, default=20, help="sequential matcher overlap")
    sp.add_argument("--mapper", choices=["colmap", "glomap"], default="colmap")
    sp.add_argument("--glomap", help="path to glomap executable")
    sp.add_argument("--camera-model", default="OPENCV")
    sp.add_argument("--no-gpu", action="store_true", help="CPU SIFT (if the GPU build fails on your card)")
    sp.add_argument("--fresh", action="store_true", help="delete the previous database and models")
    sp.set_defaults(func=cmd_colmap)

    sp = scene_cmd("train", "train the Gaussian splat with gsplat (MCMC, 8 GB presets)", dry=True)
    sp.add_argument("--preset", choices=["8gb", "6gb", "quick"], default="8gb")
    sp.add_argument("--cap-max", type=int, help="max Gaussians (overrides the preset)")
    sp.add_argument("--sh-degree", type=int, choices=[0, 1, 2, 3])
    sp.add_argument("--steps", type=int)
    sp.add_argument("--data-factor", type=int, choices=[1, 2, 4],
                    help="train on photos this many times smaller (default: the preset's size limit)")
    sp.add_argument("--source", choices=["auto", "posed", "colmap"], default="auto",
                    help="training poses: the phone's (posed/) or COLMAP's (default: posed if imported)")
    sp.add_argument("--viewer", action="store_true", help="keep gsplat's live web viewer (port 8080)")
    sp.add_argument("--python", help="training interpreter (default capture/.venv-train)")
    sp.add_argument("--gsplat-dir", help="gsplat checkout (default capture/third_party/gsplat)")
    sp.add_argument("extra", nargs=argparse.REMAINDER, help="extra trainer flags after --")
    sp.set_defaults(func=cmd_train)

    sp = scene_cmd("mesh", "bring the LiDAR mesh into the world frame and detect floors")
    sp.add_argument("--input", required=True, help="LiDAR export (.glb/.gltf/.obj/.ply)")
    sp.add_argument("--up", default="auto", help="auto, +y, -y, +z, -z, +x, -x")
    sp.add_argument("--units", default="auto", help="auto, m, cm, mm, in, ft")
    sp.add_argument("--no-square", action="store_true", help="don't rotate walls onto the X/Z axes")
    sp.set_defaults(func=cmd_mesh)

    sp = scene_cmd("align", "align the splat to the mesh (writes align/transform.json)")
    sp.add_argument("--splat", help="splat PLY (default train/splat.ply)")
    g = sp.add_mutually_exclusive_group()
    g.add_argument("--auto", action="store_true", help="automatic alignment")
    g.add_argument("--points", help="JSON with >= 3 point pairs (default align/points.json if present)")
    g.add_argument("--check", action="store_true", help="assume both are already aligned; just ICP + report")
    g.add_argument("--export-picking", action="store_true",
                   help="write a coloured point cloud + template for picking point pairs by hand")
    sp.add_argument("--no-icp", action="store_true", help="skip ICP refinement")
    sp.set_defaults(func=cmd_align)

    sp = scene_cmd("web", "build web assets (mesh.glb, collision.glb, splat_*.spz) and scene.json")
    sp.add_argument("--name", help="display name for the scene")
    sp.add_argument("--splat", help="splat PLY (default train/splat.ply)")
    sp.add_argument("--mesh-tris", type=int, default=250_000)
    sp.add_argument("--collision-tris", type=int, default=40_000)
    sp.add_argument("--splat-high", type=int, default=1_000_000, help="splat budget, desktop tier")
    sp.add_argument("--splat-low", type=int, default=300_000, help="splat budget, phone tier")
    sp.add_argument("--sh-high", type=int, default=1, choices=[0, 1, 2, 3])
    sp.add_argument("--sh-low", type=int, default=0, choices=[0, 1, 2, 3])
    sp.add_argument("--min-opacity", type=float, default=0.02)
    sp.add_argument("--max-scale", type=float, default=1.0, help="drop splats larger than this (m)")
    sp.add_argument("--crop-margin", type=float, default=0.75, help="keep splats this close to the house (m)")
    sp.add_argument("--no-crop", action="store_true")
    sp.add_argument("--keep-floaters", action="store_true")
    sp.add_argument("--decimator", choices=["adaptive", "prune"], default="adaptive")
    sp.add_argument("--spz-version", type=int, choices=[3, 4], default=3)
    sp.add_argument("--keep-build", action="store_true", help="keep web/_build intermediates")
    sp.set_defaults(func=cmd_web)

    sp = scene_cmd("demo", "generate a synthetic house (mesh + splat) to try the pipeline")
    sp.add_argument("--seed", type=int, default=7)
    sp.add_argument("--splats", type=int, default=400_000)
    sp.set_defaults(func=cmd_demo)

    sp = scene_cmd("status", "show which pipeline stages are done")
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("patch-gsplat", help="apply Spectra's Windows build fixes to a gsplat checkout "
                                             "(used by setup-train.ps1)")
    sp.add_argument("gsplat_dir")
    sp.set_defaults(func=cmd_patch_gsplat)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if getattr(args, "extra", None) and args.extra[:1] == ["--"]:
        args.extra = args.extra[1:]
    paths = resolve_scene(args.scene) if hasattr(args, "scene") else None
    try:
        args.func(args, paths)
    except (ToolError, FileNotFoundError, ValueError) as exc:
        log.error(str(exc))
        return 1
    except KeyboardInterrupt:
        log.error("interrupted")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
