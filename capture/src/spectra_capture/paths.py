"""Standard on-disk layout of a Spectra scene.

scenes/<name>/            (a Spectra project folder)
  project.json  name, capture type, units      measurements.json  saved measurements + calibration
  thumbnail.jpg the picture on the start screen
  raw/        your inputs: LiDAR export (.glb/.obj/.ply), capture/ (posed export), walkthrough video(s)
  posed/      images/, sparse/0 (COLMAP model from the phone's poses), summary.json
  frames/     images/ selected sharp frames, selection.json
  colmap/     database.db, sparse/<n>, undistorted/{images,sparse}, colmap.log
  train/      gsplat/ (trainer output), splat.ply (final trained splat)
  world/      mesh_world.glb/.ply (mesh in world frame), mesh_world.json
  align/      transform.json (splat -> world), preview.ply, picking/, points.json
  web/        scene.json, mesh.glb, collision.glb, splat_high.spz, splat_low.spz
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .tools import REPO_DIR


@dataclass(frozen=True)
class ScenePaths:
    root: Path

    # project
    @property
    def project_file(self) -> Path: return self.root / "project.json"
    @property
    def measurements(self) -> Path: return self.root / "measurements.json"
    @property
    def thumbnail(self) -> Path: return self.root / "thumbnail.jpg"

    # inputs
    @property
    def raw(self) -> Path: return self.root / "raw"
    @property
    def capture_raw(self) -> Path: return self.raw / "capture"

    # posed capture (phone poses -> COLMAP-format dataset)
    @property
    def posed(self) -> Path: return self.root / "posed"
    @property
    def posed_images(self) -> Path: return self.posed / "images"
    @property
    def posed_sparse(self) -> Path: return self.posed / "sparse" / "0"
    @property
    def posed_summary(self) -> Path: return self.posed / "summary.json"

    # frames
    @property
    def frames(self) -> Path: return self.root / "frames"
    @property
    def frames_images(self) -> Path: return self.frames / "images"
    @property
    def frames_candidates(self) -> Path: return self.frames / "_candidates"
    @property
    def frames_selection(self) -> Path: return self.frames / "selection.json"

    # colmap
    @property
    def colmap(self) -> Path: return self.root / "colmap"
    @property
    def colmap_db(self) -> Path: return self.colmap / "database.db"
    @property
    def colmap_sparse(self) -> Path: return self.colmap / "sparse"
    @property
    def colmap_undistorted(self) -> Path: return self.colmap / "undistorted"
    @property
    def colmap_summary(self) -> Path: return self.colmap / "summary.json"

    # training
    @property
    def train(self) -> Path: return self.root / "train"
    @property
    def train_results(self) -> Path: return self.train / "gsplat"
    @property
    def train_splat(self) -> Path: return self.train / "splat.ply"

    # world mesh
    @property
    def world(self) -> Path: return self.root / "world"
    @property
    def world_mesh_glb(self) -> Path: return self.world / "mesh_world.glb"
    @property
    def world_mesh_ply(self) -> Path: return self.world / "mesh_world.ply"
    @property
    def world_info(self) -> Path: return self.world / "mesh_world.json"

    # alignment
    @property
    def align(self) -> Path: return self.root / "align"
    @property
    def transform(self) -> Path: return self.align / "transform.json"
    @property
    def points(self) -> Path: return self.align / "points.json"
    @property
    def preview(self) -> Path: return self.align / "preview.ply"
    @property
    def picking(self) -> Path: return self.align / "picking"

    # web
    @property
    def web(self) -> Path: return self.root / "web"
    @property
    def web_build(self) -> Path: return self.web / "_build"
    @property
    def manifest(self) -> Path: return self.web / "scene.json"


def resolve_scene(arg: str) -> ScenePaths:
    """A bare name like 'home' maps to <repo>/scenes/home; anything with a separator is a path."""
    if arg not in (".", "..") and "/" not in arg and "\\" not in arg and ":" not in arg:
        return ScenePaths((REPO_DIR / "scenes" / arg).resolve())
    return ScenePaths(Path(arg).expanduser().resolve())
