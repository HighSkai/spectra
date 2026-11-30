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
from .runtime import training_home
from .tools import IS_WINDOWS, ToolError, capture_output, run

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
    venv = training_home() / ".venv-train"
    return venv / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def kernel_cache_dir() -> Path:
    """Where PyTorch caches gsplat's compiled CUDA kernels (TORCH_EXTENSIONS_DIR).

    Inside the training folder (capture/ in a source checkout) rather than PyTorch's default under
    %LOCALAPPDATA%: self-contained, shared by the app, the command line and setup-train.ps1, and unaffected by sandboxed hosts that redirect AppData (ninja's relative header
    paths then resolve elsewhere and every run rebuilds the C++ files).
    """
    return training_home() / ".torch-extensions"


def default_gsplat() -> Path:
    return training_home() / "third_party" / "gsplat"


def build_command(python: Path, trainer: Path, data_dir: Path, result_dir: Path, preset: str,
                  cap_max: int | None = None, sh_degree: int | None = None, max_steps: int | None = None,
                  viewer: bool = False, extra: list[str] | None = None, metric: bool = False) -> list[str]:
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
    if metric:
        # Posed captures are already in the world frame (metres): train there, so the splat needs
        # no alignment afterwards and lines up with the LiDAR mesh exactly.
        cmd.append("--no-normalize-world-space")
    return cmd + list(extra or [])


def dataset_for(paths: ScenePaths, source: str = "auto") -> tuple[Path, bool]:
    """(training data dir, already metric/world-frame?) - the phone's poses win over COLMAP's."""
    posed_ok = (paths.posed_sparse / "images.bin").exists() and paths.posed_images.exists()
    colmap_ok = (paths.colmap_undistorted / "sparse").exists()
    if source == "posed" or (source == "auto" and posed_ok):
        return paths.posed, True
    if source == "colmap" or (source == "auto" and colmap_ok):
        return paths.colmap_undistorted, False
    return (paths.posed, True) if posed_ok else (paths.colmap_undistorted, False)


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


# gsplat's trainer reads COLMAP models with a fork of pycolmap that unpacks 8-byte counts with
# struct "L", which is 4 bytes on Windows ("unpack requires a buffer of 4 bytes"), and builds
# np.uint64(-1), which numpy 2 rejects. Its text-format reader is Python 2 code, so binary it is.
PYCOLMAP_FIXES = [
    ("struct.unpack('L', f.read(8))", "struct.unpack('<Q', f.read(8))"),
    ("struct.unpack('IiLL', f.read(24))", "struct.unpack('<iiQQ', f.read(24))"),
    ("struct.pack('L',", "struct.pack('<Q',"),
    ("struct.Struct('IiLL')", "struct.Struct('<iiQQ')"),
    ("np.uint64(-1)", "np.uint64(2**64 - 1)"),
]


def patch_pycolmap_source(text: str) -> tuple[str, int]:
    n = 0
    for old, new in PYCOLMAP_FIXES:
        n += text.count(old)
        text = text.replace(old, new)
    return text, n


def patch_pycolmap(python: Path) -> None:
    """Apply PYCOLMAP_FIXES to the training venv's pycolmap (idempotent)."""
    rc, out = capture_output([python, "-c", "import importlib.util as u; s = u.find_spec('pycolmap'); "
                                            "print(s.origin if s else '')"])
    origin = out.strip().splitlines()[-1] if rc == 0 and out.strip() else ""
    if not origin:
        return
    f = Path(origin).parent / "scene_manager.py"
    if not f.exists():
        return
    text, n = patch_pycolmap_source(f.read_text(encoding="utf-8"))
    if n:
        f.write_text(text, encoding="utf-8")
        log.info(f"patched pycolmap for Windows / numpy 2 ({n} fixes in {f.name})")


# gsplat compiles its CUDA kernels on first use (JIT). Two things in v1.5.3 break that with MSVC:
#  1. The JIT path passes GCC-only flags for the C++ files ("D8021 invalid numeric argument
#     '/Wno-attributes'"); gsplat's own setup.py already skips them on Windows.
#  2. Two explicit template instantiations put `const` on by-value parameters that the header
#     declares without it. Standard C++ ignores top-level const there, but MSVC encodes it in the
#     symbol name, so linking fails with LNK2019 for 38 launch_* kernels. Dropping it is a no-op
#     everywhere else.
_GSPLAT_CFLAGS = re.compile(r'extra_cflags = \[opt_level, "-Wno-attributes"\](?! if os\.name)')
_GSPLAT_CFLAGS_FIX = 'extra_cflags = [opt_level, "-Wno-attributes"] if os.name != "nt" else ["/O2"]  # spectra: MSVC'
_GSPLAT_INSTANTIATIONS = {
    "RasterizeToPixels2DGSBwd.cu": re.compile(
        r"const (at::Tensor (?:v_means2d|v_ray_transforms|v_colors|v_opacities|v_normals|v_densify)\b)"),
    "RasterizeToPixelsFromWorld3DGSFwd.cu": re.compile(
        r"const ((?:ShutterType rs_type|at::Tensor (?:renders|alphas|last_ids))\b)"),
}


def patch_gsplat_source(text: str) -> tuple[str, int]:
    """Fix 1 (backend flags). Matches the expression itself, so CRLF checkouts don't matter."""
    return _GSPLAT_CFLAGS.subn(_GSPLAT_CFLAGS_FIX, text)


def patch_gsplat_instantiations(text: str, pattern: re.Pattern) -> tuple[str, int]:
    """Fix 2, only inside the `#define __INS__` ... `#undef __INS__` block."""
    a = text.find("#define __INS__")
    b = text.find("#undef __INS__", a)
    if a < 0 or b < 0:
        return text, 0
    block, n = pattern.subn(r"\1", text[a:b])
    return text[:a] + block + text[b:], n


def _read_keep_eol(f: Path) -> str:
    with open(f, encoding="utf-8", newline="") as fh:  # keep CRLF as is; it is written back unchanged
        return fh.read()


def patch_gsplat(gsplat_dir: Path) -> int:
    """Apply both fixes to a gsplat checkout (idempotent). Returns the number of edits."""
    cuda = gsplat_dir / "gsplat" / "cuda"
    edits = []
    f = cuda / "_backend.py"
    if f.exists():
        edits.append((f, *patch_gsplat_source(_read_keep_eol(f))))
    for name, pattern in _GSPLAT_INSTANTIATIONS.items():
        f = cuda / "csrc" / name
        if f.exists():
            edits.append((f, *patch_gsplat_instantiations(_read_keep_eol(f), pattern)))
    total = 0
    for f, text, n in edits:
        if n:
            f.write_text(text, encoding="utf-8", newline="")
            total += n
    if total:
        log.info(f"patched gsplat for MSVC ({total} edits)")
    return total


def msvc_cl_flags(current: str) -> str:
    """%CL% for gsplat's JIT kernel build: CUDA 13's CCCL headers need MSVC's conforming preprocessor.

    cl.exe reads extra options from %CL%, including when nvcc runs it for host code.
    """
    return current if "Zc:preprocessor" in current else f"/Zc:preprocessor {current}".strip()


def latest_ply(result_dir: Path) -> Path | None:
    plys = sorted((result_dir / "ply").glob("point_cloud_*.ply"),
                  key=lambda p: int(re.findall(r"\d+", p.stem)[-1]))
    return plys[-1] if plys else None


def train(paths: ScenePaths, *, preset: str = "8gb", python: Path | None = None,
          gsplat_dir: Path | None = None, cap_max: int | None = None, sh_degree: int | None = None,
          max_steps: int | None = None, viewer: bool = False, extra: list[str] | None = None,
          source: str = "auto", dry_run: bool = False) -> Path | None:
    python = python or default_python()
    gsplat_dir = gsplat_dir or default_gsplat()
    trainer = gsplat_dir / "examples" / "simple_trainer.py"
    data_dir, metric = dataset_for(paths, source)
    if not dry_run:
        if not python.exists():
            raise ToolError(f"training python not found at {python} - run scripts/setup-train.ps1 "
                            "or pass --python")
        if not trainer.exists():
            raise ToolError(f"{trainer} not found - run scripts/setup-train.ps1 or pass --gsplat-dir")
        if not (data_dir / "images").exists() or not (data_dir / "sparse").exists():
            raise ToolError(f"{data_dir} has no images/ + sparse/ - import a posed capture or run "
                            "`spectra-capture colmap` first")
    log.info(f"training data: {data_dir}" + (" (phone poses, world frame)" if metric else " (COLMAP poses)"))

    result_dir = paths.train_results
    cmd = build_command(python, trainer, data_dir, result_dir, preset, cap_max, sh_degree, max_steps,
                        viewer, extra, metric=metric)
    env = dict(os.environ)
    if not dry_run:
        msvc = msvc_environment()
        if msvc:
            env.update(msvc)
            log.info("using the Visual Studio x64 build environment for CUDA kernel compilation")
        env.setdefault("DISTUTILS_USE_SDK", "1")
        env["PYTHONUTF8"] = "1"
        env["CL"] = msvc_cl_flags(env.get("CL", ""))
        # as if the training venv were activated: PyTorch's kernel build runs `ninja` from PATH
        env["PATH"] = str(Path(python).parent) + os.pathsep + env.get("PATH", "")
        # gsplat's compiled kernels are cached next to the training venv (the same place setup-train.ps1
        # builds them), so they are built once, not again for every new environment.
        env.setdefault("TORCH_EXTENSIONS_DIR", str(kernel_cache_dir()))
        patch_pycolmap(python)
        if IS_WINDOWS:
            patch_gsplat(gsplat_dir)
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
