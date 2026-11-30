"""Web-ready assets + scene.json manifest for the viewer.

Mesh:  world mesh -> gltfpack -> mesh.glb (simplified, meshopt-compressed, for rendering)
                              -> collision.glb (heavily simplified, plain glTF, for walk-mode collision)
Splat: trained splat -> world frame (alignment transform, SH rotated) -> cleanup
       (NaN, faint, huge, outside the house, statistical floaters) -> per-tier SH degree and
       splat budget -> splat-transform -> .spz (about 10x smaller than PLY)
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import trimesh

from . import log
from .align import load_transform
from .gaussians import Gaussians, load_gaussians, save_gaussians
from .geometry import Similarity, statistical_inliers
from .paths import ScenePaths
from .plyio import ply_element_count
from .tools import ToolError, node_tool, run

MANIFEST_VERSION = 1


@dataclass
class WebOptions:
    mesh_tris: int = 250_000
    collision_tris: int = 40_000
    splat_high: int = 1_000_000
    splat_low: int = 300_000
    sh_high: int = 1
    sh_low: int = 0
    min_opacity: float = 0.02
    max_scale: float = 1.0          # m; larger splats are almost always background blobs
    crop_margin: float = 0.75       # m around the mesh bounds; negative disables cropping
    outliers: bool = True
    decimator: str = "adaptive"     # adaptive (splat-transform) | prune (keep most important)
    spz_version: int = 3
    splat: Path | None = None


def _gltfpack(inp: Path, out: Path, ratio: float, error: float, extra: list[str], report: Path,
              target: int | None = None) -> dict:
    """Simplify + pack. LiDAR noise can stop the error-bounded simplifier early; if the result
    overshoots the triangle target by >15 %, retry in aggressive mode."""
    def once(aggressive: bool) -> dict:
        cmd = [*node_tool("gltfpack"), "-i", inp, "-o", out]
        if ratio < 1.0:
            cmd += ["-si", f"{ratio:.6f}", "-se", f"{error}"] + (["-sa"] if aggressive else [])
        cmd += [*extra, "-r", report]
        run(cmd, quiet=True)
        try:
            return json.loads(report.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    rep = once(False)
    got = _triangles_from_report(rep)
    if target and ratio < 1.0 and got and got > 1.15 * target:
        log.info(f"{got:,} triangles after error-bounded simplification; retrying aggressively")
        rep = once(True)
    return rep


def _triangles_from_report(rep: dict) -> int | None:  # gltfpack -r report: render.triangleCount
    count = rep.get("render", {}).get("triangleCount")
    return int(count) if count is not None else None


def build_mesh(paths: ScenePaths, opts: WebOptions) -> dict:
    src = paths.world_mesh_glb
    mesh = trimesh.load(str(src), force="mesh")
    tris = len(mesh.faces)
    build = paths.web_build
    build.mkdir(parents=True, exist_ok=True)

    log.step(f"Render mesh ({tris:,} -> <= {opts.mesh_tris:,} triangles, meshopt compressed)")
    r = min(1.0, opts.mesh_tris / tris)
    out = paths.web / "mesh.glb"
    rep = _gltfpack(src, out, r, 0.002, ["-vpf", "-cc"], build / "mesh.report.json", opts.mesh_tris)
    mesh_tris = _triangles_from_report(rep)

    log.step(f"Collision mesh (<= {opts.collision_tris:,} triangles, uncompressed)")
    rc = min(1.0, opts.collision_tris / tris)
    cout = paths.web / "collision.glb"
    _gltfpack(src, cout, rc, 0.01, ["-noq"], build / "collision.report.json", opts.collision_tris)
    coll = trimesh.load(str(cout), force="mesh")
    log.ok(f"mesh.glb {out.stat().st_size / 1e6:.2f} MB"
           + (f", {mesh_tris:,} tris" if mesh_tris else "")
           + f"; collision.glb {cout.stat().st_size / 1e6:.2f} MB, {len(coll.faces):,} tris")
    return {
        "mesh": {"url": "mesh.glb", "triangles": mesh_tris, "bytes": out.stat().st_size,
                 "compression": "EXT_meshopt_compression"},
        "collision": {"url": "collision.glb", "triangles": int(len(coll.faces)), "bytes": cout.stat().st_size},
    }


def _inside(points: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    return np.all((points >= lo) & (points <= hi), axis=1)


def clean_splat(g: Gaussians, opts: WebOptions, bounds: tuple[np.ndarray, np.ndarray] | None) -> Gaussians:
    n0 = len(g)
    keep = g.finite_mask()
    keep &= g.opacities() >= opts.min_opacity
    keep &= g.scales().max(1) <= opts.max_scale
    counts = {"invalid/faint/huge": int(n0 - keep.sum())}
    if bounds is not None and opts.crop_margin >= 0:
        inside = _inside(g.means, bounds[0] - opts.crop_margin, bounds[1] + opts.crop_margin)
        counts["outside house"] = int((keep & ~inside).sum())
        keep &= inside
    g = g.subset(keep)
    if opts.outliers and len(g) > 1000:
        inl = statistical_inliers(g.means.astype(np.float64), k=12, std_ratio=3.0)
        counts["isolated floaters"] = int((~inl).sum())
        g = g.subset(inl)
    log.info(f"cleanup: {n0:,} -> {len(g):,} splats (removed " +
             ", ".join(f"{v:,} {k}" for k, v in counts.items()) + ")")
    return g


def build_splats(paths: ScenePaths, opts: WebOptions, bounds) -> list[dict]:
    src = opts.splat or paths.train_splat
    if not src.exists():
        log.warn(f"no splat at {src}; skipping the realistic layer")
        return []
    build = paths.web_build
    build.mkdir(parents=True, exist_ok=True)
    st = node_tool("splat-transform")

    log.step(f"Splat: {src.name}")
    g = load_gaussians(src)
    log.info(f"{len(g):,} splats, SH degree {g.sh_degree}")
    if paths.transform.exists():
        sim = load_transform(paths.transform)
        made_for = json.loads(paths.transform.read_text(encoding="utf-8")).get("splat")
        if made_for and Path(made_for).resolve() != src.resolve():
            log.warn(f"align/transform.json was computed for {made_for}, not {src} - "
                     "re-run `spectra-capture align` if this is a different splat")
        log.info(f"applying alignment (scale {sim.s:.4f}) and rotating SH coefficients")
    else:
        log.warn("no align/transform.json - assuming the splat is already in the world frame")
        sim = Similarity.identity()
    g = clean_splat(g.transformed(sim), opts, bounds)
    world_ply = build / "splat_world.ply"
    save_gaussians(world_ply, g, comments=["spectra world frame: y-up, meters"])

    tiers = []
    for name, budget, sh in (("high", opts.splat_high, opts.sh_high), ("low", opts.splat_low, opts.sh_low)):
        gt = g.with_sh_degree(sh)
        tier_ply = build / f"splat_{name}.ply"
        if len(gt) > budget:
            if opts.decimator == "adaptive":
                tmp = build / f"splat_{name}_full.ply"
                save_gaussians(tmp, gt)
                log.info(f"{name}: adaptive decimation {len(gt):,} -> {budget:,}")
                run([*st, "-w", "-q", tmp, "--decimate-adaptive", str(budget), tier_ply], quiet=True)
                tmp.unlink(missing_ok=True)
            else:
                idx = np.argsort(-gt.importance())[:budget]
                save_gaussians(tier_ply, gt.subset(np.sort(idx)))
        else:
            save_gaussians(tier_ply, gt)
        count = ply_element_count(tier_ply)
        out = paths.web / f"splat_{name}.spz"
        run([*st, "-w", "-q", "--spz-version", str(opts.spz_version), tier_ply, "-m", out], quiet=True)
        size = out.stat().st_size
        log.ok(f"splat_{name}.spz: {count:,} splats, SH {sh}, {size / 1e6:.1f} MB")
        tiers.append({"id": name, "url": out.name, "count": count, "shDegree": sh, "bytes": size,
                      "format": f"spz-v{opts.spz_version}"})
    return tiers


def _merge_floors(new: list[dict], old: list[dict]) -> list[dict]:
    names = {f.get("index", f.get("id")): f.get("name") for f in old}
    out = []
    for f in new:
        label = names.get(f["index"]) or ("Ground floor" if f["index"] == 0 else f"Floor {f['index']}")
        out.append({"id": f["index"], "name": label, "elevation": f["elevation"],
                    "ceiling": f["ceiling"], "area": f["area"]})
    return out


def build_web(paths: ScenePaths, opts: WebOptions, name: str | None = None) -> dict:
    paths.web.mkdir(parents=True, exist_ok=True)
    old = json.loads(paths.manifest.read_text(encoding="utf-8")) if paths.manifest.exists() else {}
    world = json.loads(paths.world_info.read_text(encoding="utf-8")) if paths.world_info.exists() else None

    assets: dict = {}
    bounds = None
    if world and paths.world_mesh_glb.exists():
        assets.update(build_mesh(paths, opts))
        bounds = (np.array(world["bounds"]["min"]), np.array(world["bounds"]["max"]))
        # Measurements are taken on the full-resolution world mesh, never on the simplified one.
        assets["measure"] = {"url": "../world/mesh_world.glb", "triangles": world.get("triangles"),
                             "bytes": paths.world_mesh_glb.stat().st_size}
    else:
        log.warn("no world mesh (run `spectra-capture mesh`); measuring, walk mode and mesh mode need it")

    splats = build_splats(paths, opts, bounds)
    if splats:
        assets["splats"] = splats
    if not assets:
        raise ToolError("nothing to build: no world mesh and no splat")

    alignment = None
    if paths.transform.exists():
        t = json.loads(paths.transform.read_text(encoding="utf-8"))
        alignment = {"method": t.get("method"), **t.get("metrics", {})}

    manifest = {
        "spectra": MANIFEST_VERSION,
        "name": name or old.get("name") or paths.root.name,
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "frame": {"up": "+y", "units": "meters", "handedness": "right",
                  "origin": "ground floor at y=0, footprint centred on x/z"},
        "bounds": world["bounds"] if world else None,
        "floors": _merge_floors(world["floors"], old.get("floors", [])) if world else [],
        "assets": assets,
        "alignment": alignment,
    }
    paths.manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    log.ok(f"wrote {paths.manifest}")
    return manifest


def clean_build_dir(paths: ScenePaths) -> None:
    shutil.rmtree(paths.web_build, ignore_errors=True)
