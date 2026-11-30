"""Projects on disk: one folder per scan, in the projects folder (Documents/Spectra by default).

A project folder is a pipeline scene folder (see paths.py) plus:
  project.json       {"spectra_project": 1, "name", "kind", "created", "sources": {...}}
  measurements.json  written by the viewer (measurements, calibration, units)
  thumbnail.jpg      the picture on the start screen
Deleting a project moves its folder into <projects>/.trash, it is never erased outright.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .. import runtime
from ..paths import ScenePaths
from ..train import default_gsplat, default_python

PROJECT_VERSION = 1
ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MAX_MEASUREMENTS_BYTES = 8 * 1024 * 1024
MEASURE_TYPES = {"distance", "path", "area", "angle", "height", "planes", "point"}

# Pipeline steps per kind of capture: (step id, title).
PIPELINES: dict[str, list[tuple[str, str]]] = {
    "posed": [("import", "Import capture"), ("train", "Train Gaussian splat"), ("align", "Check alignment"),
              ("web", "Build scene")],
    "mesh-video": [("mesh", "Prepare LiDAR mesh"), ("frames", "Extract video frames"),
                   ("colmap", "Solve camera poses (COLMAP)"), ("train", "Train Gaussian splat"),
                   ("align", "Align splat to mesh"), ("web", "Build scene")],
    "mesh": [("mesh", "Prepare LiDAR mesh"), ("web", "Build scene")],
    "demo": [("demo", "Generate demo house"), ("mesh", "Prepare LiDAR mesh"), ("align", "Align splat to mesh"),
             ("web", "Build scene")],
}
KIND_TITLES = {"posed": "Posed capture", "mesh-video": "Mesh + video", "mesh": "LiDAR mesh", "demo": "Demo"}


def default_root() -> Path:
    env = os.environ.get("SPECTRA_PROJECTS")
    if env:
        return Path(env).expanduser()
    docs = Path(os.environ.get("USERPROFILE", Path.home())) / "Documents"
    return (docs if docs.exists() else Path.home()) / "Spectra"


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48]
    return s or "scan"


def training_status() -> tuple[bool, str]:
    py, gs = default_python(), default_gsplat() / "examples" / "simple_trainer.py"
    how = "use Process > Set Up GPU Training" if runtime.FROZEN else \
        "use Process > Set Up GPU Training, or run capture\\scripts\\setup-train.ps1"
    if not py.exists():
        return False, f"Training isn't set up yet: {how} (needs an NVIDIA GPU)"
    if not gs.exists():
        return False, f"gsplat is missing: {how}"
    return True, "ready"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_json_atomic(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, path)


@dataclass
class Project:
    id: str
    root: Path

    @property
    def paths(self) -> ScenePaths:
        return ScenePaths(self.root)

    @property
    def meta(self) -> dict:
        return _read_json(self.paths.project_file)

    @property
    def kind(self) -> str:
        return self.meta.get("kind", "posed")

    def step_done(self, step: str) -> bool:
        p = self.paths
        return {
            "import": p.posed_summary.exists(),
            "mesh": p.world_info.exists(),
            "demo": (p.raw / "lidar_demo.ply").exists(),
            "frames": p.frames_images.exists() and next(p.frames_images.glob("*.jpg"), None) is not None,
            "colmap": (p.colmap_undistorted / "sparse").exists(),
            "train": p.train_splat.exists(),
            "align": p.transform.exists(),
            "web": p.manifest.exists(),
        }.get(step, False)

    def steps(self) -> list[dict]:
        ready, reason = training_status()
        out = []
        for sid, title in PIPELINES.get(self.kind, PIPELINES["posed"]):
            item = {"id": sid, "title": title, "done": self.step_done(sid)}
            if sid == "train" and not item["done"] and not ready:
                item["blocked"] = reason
            if sid == "align" and self.kind != "demo" and not (self.step_done("train") or ready):
                item["blocked"] = "needs a trained splat"
            out.append(item)
        return out

    def step_args(self, step: str) -> list[str]:
        """Command-line arguments for `python -m spectra_capture <step> --scene <root> ...`."""
        p, src = self.paths, self.meta.get("sources", {})
        if step == "import":
            args = []
            if src.get("capture") and not p.capture_raw.exists():
                args += ["--input", src["capture"]]
            if src.get("mesh"):
                mesh = Path(src["mesh"])
                local = p.raw / mesh.name
                args += ["--mesh", str(local if local.exists() else mesh)]
            return args
        if step == "mesh":
            mesh = src.get("mesh") or str(p.raw / "lidar_demo.ply")
            local = p.raw / Path(mesh).name
            return ["--input", str(local if local.exists() else mesh)]
        if step == "frames":
            return [a for v in src.get("videos", []) for a in ("--video", v)]
        if step == "train":
            return ["--source", "colmap" if self.kind == "mesh-video" else "auto"]
        if step == "align":
            return ["--auto"] if self.kind in ("mesh-video", "demo") else ["--check", "--no-icp"]
        if step == "web":
            return ["--name", self.meta.get("name", self.id)]
        if step == "demo":
            return []
        raise ValueError(f"unknown step {step}")

    def summary(self) -> dict:
        p, m = self.paths, self.meta
        manifest = _read_json(p.manifest)
        modified = max((f.stat().st_mtime for f in (p.project_file, p.measurements, p.manifest) if f.exists()),
                       default=0)
        splats = manifest.get("assets", {}).get("splats") or []
        return {
            "id": self.id, "name": m.get("name", self.id), "kind": self.kind,
            "kindTitle": KIND_TITLES.get(self.kind, self.kind), "created": m.get("created"),
            "modified": datetime.fromtimestamp(modified, timezone.utc).isoformat(timespec="seconds") if modified else None,
            "ready": p.manifest.exists(), "hasSplat": bool(splats), "thumbnail": p.thumbnail.exists(),
            "measurements": len(_read_json(p.measurements).get("items", [])),
            "path": str(self.root),
        }

    def detail(self) -> dict:
        p = self.paths
        out = self.summary()
        out["steps"] = self.steps()
        out["sources"] = self.meta.get("sources", {})
        posed = _read_json(p.posed_summary)
        if posed:
            out["capture"] = {k: posed.get(k) for k in ("format", "frames_total", "frames_used", "axes",
                                                        "registration", "notes", "points")}
        align = _read_json(p.transform)
        if align:
            out["alignment"] = {"method": align.get("method"), **align.get("metrics", {})}
        world = _read_json(p.world_info)
        if world:
            out["mesh"] = {"triangles": world.get("triangles"), "bounds": world.get("bounds"),
                           "units": world.get("detected", {}).get("units"), "source": world.get("source")}
        return out


class Library:
    def __init__(self, root: Path) -> None:
        self.root = root.expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def get(self, pid: str) -> Project | None:
        if not ID.match(pid or ""):
            return None
        root = (self.root / pid).resolve()
        if root.parent != self.root or not (root / "project.json").exists():
            return None
        return Project(pid, root)

    def list(self) -> list[dict]:
        out = []
        for d in self.root.iterdir():
            if d.is_dir() and ID.match(d.name) and (d / "project.json").exists():
                out.append(Project(d.name, d).summary())
        out.sort(key=lambda s: s.get("modified") or s.get("created") or "", reverse=True)
        return out

    def create(self, name: str, kind: str, sources: dict | None = None, pid: str | None = None) -> Project:
        if kind not in PIPELINES:
            raise ValueError(f"unknown kind {kind!r}")
        name = (name or "").strip()[:80] or "Untitled scan"
        base = pid or slugify(name)
        pid, n = base, 2
        while (self.root / pid).exists():
            pid, n = f"{base}-{n}", n + 1
        root = self.root / pid
        root.mkdir(parents=True)
        clean = {}
        for k, v in (sources or {}).items():
            if k == "videos":
                clean[k] = [str(Path(x).expanduser()) for x in v if x]
            elif v:
                clean[k] = str(Path(v).expanduser())
        write_json_atomic(root / "project.json", {"spectra_project": PROJECT_VERSION, "name": name, "kind": kind,
                                                  "created": _now(), "sources": clean})
        return Project(pid, root)

    def rename(self, project: Project, name: str) -> None:
        meta = project.meta
        meta["name"] = name.strip()[:80] or meta.get("name", project.id)
        write_json_atomic(project.paths.project_file, meta)

    def trash(self, project: Project) -> Path:
        bin_ = self.root / ".trash"
        bin_.mkdir(exist_ok=True)
        dest = bin_ / f"{project.id}-{time.strftime('%Y%m%d-%H%M%S')}"
        shutil.move(str(project.root), str(dest))
        return dest


# --------------------------------------------------------------------------- measurements


def _finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _point(p) -> bool:
    return isinstance(p, list) and len(p) == 3 and all(_finite(c) for c in p)


def validate_measurements(data) -> dict:
    """Shape check of what the viewer saves (it's our own page, but a bad save must not corrupt a file)."""
    if not isinstance(data, dict) or not isinstance(data.get("items", []), list):
        raise ValueError("expected {items: [...]}")
    items = data.get("items", [])
    if len(items) > 10_000:
        raise ValueError("too many measurements")
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get("id"), str) or len(it["id"]) > 64:
            raise ValueError("measurement without a valid id")
        if it.get("type") not in MEASURE_TYPES:
            raise ValueError(f"unknown measurement type {it.get('type')!r}")
        pts = it.get("points", [])
        if not isinstance(pts, list) or len(pts) > 2000 or not all(_point(p) for p in pts):
            raise ValueError(f"measurement {it['id']}: points must be [x, y, z] numbers")
        if not isinstance(it.get("name", ""), str) or len(it.get("name", "")) > 200:
            raise ValueError(f"measurement {it['id']}: bad name")
    cal = data.get("calibration")
    if cal is not None:
        if not isinstance(cal, dict) or not _finite(cal.get("scale", 1)) or not 0.5 <= cal.get("scale", 1) <= 2:
            raise ValueError("calibration scale must be a number between 0.5 and 2")
    return data
