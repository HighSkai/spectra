"""Train the Gaussian splat with gsplat's reference trainer (MCMC strategy), tuned for 8 GB VRAM.

Runs examples/simple_trainer.py from a gsplat checkout inside the separate
training venv (capture/.venv-train, created by scripts/setup-train.ps1).

Why these settings fit in 8 GB:
* MCMC keeps a hard cap on the number of Gaussians (cap_max), so memory does not
  balloon late in training the way densification-based strategies can.
* Frames are already <= 1600 px on the long side (data_factor 1).
* --packed rasterization trades a little speed for lower memory.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import log
from .paths import ScenePaths
from .tools import CAPTURE_DIR, IS_WINDOWS, ToolError, capture_output, run

PRESETS: dict[str, dict] = {
    # default: whole-house capture on an 8 GB laptop GPU (roughly an hour; not yet measured)
    "8gb": {"cap_max": 1_200_000, "sh_degree": 3, "max_steps": 30_000},
    # if 8gb runs out of memory (very large frames count / other apps on the GPU)
    "6gb": {"cap_max": 700_000, "sh_degree": 2, "max_steps": 30_000},
    # 10-15 minute preview to check poses and coverage before a full run
    "quick": {"cap_max": 400_000, "sh_degree": 1, "max_steps": 7_000},
}

_FLAG = re.compile(r"--([A-Za-z0-9_.\-]+)")


def default_python() -> Path:
    venv = CAPTURE_DIR / ".venv-train"
    return venv / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def default_gsplat() -> Path:
    return CAPTURE_DIR / "third_party" / "gsplat"


def build_command(python: Path, trainer: Path, data_dir: Path, result_dir: Path, preset: str,
                  cap_max: int | None = None, sh_degree: int | None = None, max_steps: int | None = None,
                  viewer: bool = False, extra: list[str] | None = None) -> list[str]:
    p = dict(PRESETS[preset])
    for k, v in (("cap_max", cap_max), ("sh_degree", sh_degree), ("max_steps", max_steps)):
        if v is not None:
            p[k] = v
    steps = str(p["max_steps"])
    cmd = [str(python), str(trainer), "mcmc",
           "--data_dir", str(data_dir), "--data_factor", "1", "--result_dir", str(result_dir),
           "--max_steps", steps, "--strategy.cap-max", str(p["cap_max"]), "--sh_degree", str(p["sh_degree"]),
           "--save_ply", "--ply_steps", steps, "--save_steps", steps,
           # evaluation needs held-out frames; keep all but one for training
           "--eval_steps", "-1", "--test_every", "100000",
           "--packed", "--disable_video"]
    if not viewer:
        cmd.append("--disable_viewer")
    return cmd + list(extra or [])


def _norm(flag: str) -> str:
    return flag.replace("_", "-").lower()


def filter_supported(cmd: list[str], help_text: str) -> list[str]:
    """Drop optional flags the installed trainer doesn't know (gsplat versions differ)."""
    known = {_norm(f) for f in _FLAG.findall(help_text)}
    if not known:
        return cmd
    required = {"data-dir", "data-factor", "result-dir"}
    out, i = cmd[:3], 3
    while i < len(cmd):
        tok = cmd[i]
        vals = []
        j = i + 1
        while j < len(cmd) and not (cmd[j].startswith("--") and not re.fullmatch(r"--?\d+", cmd[j])):
            vals.append(cmd[j])
            j += 1
        name = _norm(tok[2:])
        if name in known or name in required:
            out += [tok, *vals]
        else:
            log.warn(f"this gsplat version has no {tok}; leaving it out")
        i = j
    return out


def msvc_environment() -> dict[str, str] | None:
    """Environment of the VS x64 developer prompt, so gsplat can JIT-compile its CUDA kernels."""
    if not IS_WINDOWS or shutil.which("cl"):
        return None
    vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / \
        "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if not vswhere.exists():
        return None
    rc, out = capture_output([vswhere, "-latest", "-products", "*", "-requires",
                              "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property",
                              "installationPath"])
    path = out.strip().splitlines()[0] if rc == 0 and out.strip() else ""
    vcvars = Path(path) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
    if not path or not vcvars.exists():
        return None
    with tempfile.NamedTemporaryFile("w", suffix=".bat", delete=False) as bat:
        bat.write(f'@call "{vcvars}" >nul\n@set\n')
    try:
        res = subprocess.run(["cmd", "/c", bat.name], capture_output=True, text=True, errors="replace")
    finally:
        os.unlink(bat.name)
    env = {}
    for line in res.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            env[k] = v
    return env or None


def latest_ply(result_dir: Path) -> Path | None:
    plys = sorted((result_dir / "ply").glob("point_cloud_*.ply"),
                  key=lambda p: int(re.findall(r"\d+", p.stem)[-1]))
    return plys[-1] if plys else None


def train(paths: ScenePaths, *, preset: str = "8gb", python: Path | None = None,
          gsplat_dir: Path | None = None, cap_max: int | None = None, sh_degree: int | None = None,
          max_steps: int | None = None, viewer: bool = False, extra: list[str] | None = None,
          dry_run: bool = False) -> Path | None:
    python = python or default_python()
    gsplat_dir = gsplat_dir or default_gsplat()
    trainer = gsplat_dir / "examples" / "simple_trainer.py"
    data_dir = paths.colmap_undistorted
    if not dry_run:
        if not python.exists():
            raise ToolError(f"training python not found at {python} - run scripts/setup-train.ps1 "
                            "or pass --python")
        if not trainer.exists():
            raise ToolError(f"{trainer} not found - run scripts/setup-train.ps1 or pass --gsplat-dir")
        if not (data_dir / "images").exists() or not (data_dir / "sparse").exists():
            raise ToolError(f"{data_dir} has no images/ + sparse/ - run `spectra-capture colmap` first")

    result_dir = paths.train_results
    cmd = build_command(python, trainer, data_dir, result_dir, preset, cap_max, sh_degree, max_steps,
                        viewer, extra)
    env = dict(os.environ)
    if not dry_run:
        msvc = msvc_environment()
        if msvc:
            env.update(msvc)
            log.info("using the Visual Studio x64 build environment for CUDA kernel compilation")
        env.setdefault("DISTUTILS_USE_SDK", "1")
        env["PYTHONUTF8"] = "1"
        rc, help_text = capture_output([python, trainer, "mcmc", "--help"], env=env, timeout=600)
        if rc != 0:
            raise ToolError("the trainer failed to start:\n" + help_text[-3000:])
        cmd = filter_supported(cmd, help_text)
        paths.train.mkdir(parents=True, exist_ok=True)
        (paths.train / "command.json").write_text(json.dumps(cmd, indent=2), encoding="utf-8")

    cap = cmd[cmd.index("--strategy.cap-max") + 1] if "--strategy.cap-max" in cmd else "?"
    log.step(f"Training with gsplat MCMC (preset {preset}, up to {cap} Gaussians)")
    run(cmd, cwd=gsplat_dir / "examples", env=env, inherit=True, dry_run=dry_run)
    if dry_run:
        return None
    ply = latest_ply(result_dir)
    if not ply:
        raise ToolError(f"training finished but no PLY was written under {result_dir / 'ply'}")
    shutil.copy2(ply, paths.train_splat)
    log.ok(f"trained splat: {paths.train_splat} ({paths.train_splat.stat().st_size / 1e6:.0f} MB)")
    return paths.train_splat
