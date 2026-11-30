"""Where Spectra's files are, in a source checkout or in the installed app.

Source checkout (setup.ps1)          Installed app (Spectra-win-Setup.exe, PyInstaller + Velopack)
  capture/src/spectra_capture/         %LOCALAPPDATA%\\Spectra\\current\\Spectra.exe, spectra-capture.exe
  viewer/dist/                         ...\\current\\_internal\\viewer\\
  capture/node_modules/ + node on PATH ...\\current\\_internal\\node\\node.exe + node_modules\\
  capture/scripts/                     ...\\current\\_internal\\scripts\\
  capture/.venv-train etc.             %LOCALAPPDATA%\\SpectraTraining\\.venv-train etc.

The training environment (PyTorch, gsplat, compiled kernels: several GB) lives outside the install
folder (%LOCALAPPDATA%\\Spectra), which Velopack replaces on updates and wipes when Spectra-win-Setup.exe
runs again. Uninstalling removes the default training folder too (packaging/spectra_main.py). It has
the same layout as capture/, so an installed app can also be pointed at a source checkout's capture/
folder (Preferences > GPU training) and reuse what is there.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
IS_WINDOWS = os.name == "nt"
PACKAGE_DIR = Path(__file__).resolve().parent

if FROZEN:
    APP_DIR = Path(sys.executable).resolve().parent              # Spectra.exe, spectra-capture.exe
    RESOURCES = Path(getattr(sys, "_MEIPASS", APP_DIR))          # bundled files (_internal)
    CAPTURE_DIR = RESOURCES
    REPO_DIR = RESOURCES
else:
    CAPTURE_DIR = PACKAGE_DIR.parents[1]                         # capture/
    REPO_DIR = CAPTURE_DIR.parent
    APP_DIR = CAPTURE_DIR
    RESOURCES = CAPTURE_DIR

# Node command-line tools used by the web step: name -> script inside node_modules
NODE_TOOLS = {
    "gltfpack": "gltfpack/cli.js",
    "splat-transform": "@playcanvas/splat-transform/bin/cli.mjs",
}
CLI_EXE = "spectra-capture.exe" if IS_WINDOWS else "spectra-capture"


def local_app_data() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base)


def viewer_dist() -> Path:
    env = os.environ.get("SPECTRA_VIEWER_DIST")
    if env:
        return Path(env)
    return RESOURCES / "viewer" if FROZEN else REPO_DIR / "viewer" / "dist"


def scripts_dir() -> Path:
    return RESOURCES / "scripts"


def node_command(name: str) -> list[str] | None:
    """[node, script] for a bundled Node tool, or None outside the installed app."""
    if not FROZEN or name not in NODE_TOOLS:
        return None
    node = RESOURCES / "node" / ("node.exe" if IS_WINDOWS else "node")
    script = RESOURCES / "node" / "node_modules" / NODE_TOOLS[name]
    if node.exists() and script.exists():
        return [str(node), str(script)]
    return None


def step_command(step: str, args: list[str]) -> list[str]:
    """The command that runs one pipeline step (`spectra-capture <step> ...`) in its own process."""
    if FROZEN:
        return [str(APP_DIR / CLI_EXE), step, *args]
    return [sys.executable, "-u", "-m", "spectra_capture", step, *args]


def default_training_home() -> Path:
    return local_app_data() / "SpectraTraining" if FROZEN else CAPTURE_DIR


def training_home() -> Path:
    """The folder holding .venv-train, third_party/gsplat, .python and .torch-extensions.

    SPECTRA_TRAINING_HOME overrides it (the app sets it for its processing steps from Preferences).
    """
    env = os.environ.get("SPECTRA_TRAINING_HOME")
    return Path(env).expanduser() if env else default_training_home()


def uv_exe() -> Path | None:
    """uv, which the training setup uses to create the training venv (bundled with the installed app)."""
    cands = [RESOURCES / "tools" / "uv.exe"] if FROZEN else [
        CAPTURE_DIR / ".venv" / ("Scripts/uv.exe" if IS_WINDOWS else "bin/uv")]
    for c in cands:
        if c.exists():
            return c
    return None
