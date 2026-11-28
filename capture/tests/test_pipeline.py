"""Tool-dependent tests: ffmpeg frames, web build (gltfpack + splat-transform), command lines."""

import gzip
import json
import shutil
import struct
import subprocess

import numpy as np
import pytest
import trimesh

from spectra_capture import cli
from spectra_capture.frames import extract_frames
from spectra_capture.gaussians import load_gaussians
from spectra_capture.paths import ScenePaths
from spectra_capture.tools import CAPTURE_DIR, ToolError, node_tool
from spectra_capture.train import build_command, filter_supported


def _have_node_tools():
    try:
        node_tool("gltfpack")
        node_tool("splat-transform")
        return True
    except ToolError:
        return False


needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
needs_node = pytest.mark.skipif(not _have_node_tools(), reason="run npm install in capture/")


@needs_ffmpeg
def test_frames_mixed_orientation_share_one_camera(tmp_path):
    land, port = tmp_path / "land.mp4", tmp_path / "port.mp4"
    for path, size, dur in ((land, "1920x1080", 3), (port, "1080x1920", 3)):
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                        f"testsrc2=size={size}:rate=30:duration={dur}", "-pix_fmt", "yuv420p", str(path)],
                       check=True)
    images = tmp_path / "images"
    summary = extract_frames([land, port], images, tmp_path / "cand", fps=4, keep_every=2)
    from PIL import Image
    sizes = {Image.open(p).size for p in images.glob("*.jpg")}
    assert sizes == {(1600, 900)}
    assert summary["videos"][1]["rotated"] and not summary["mixed_sizes"]
    assert summary["total"] == 12


@needs_node
def test_web_build_produces_viewer_assets(scene, tmp_path):
    paths = ScenePaths(tmp_path / "s")
    paths.raw.mkdir(parents=True)
    scene.raw_mesh.export(str(paths.raw / "scan.ply"))
    from spectra_capture.gaussians import save_gaussians
    paths.train.mkdir()
    save_gaussians(paths.train_splat, scene.splat)
    root = str(paths.root)
    assert cli.main(["mesh", "--scene", root, "--input", str(paths.raw / "scan.ply")]) == 0
    assert cli.main(["align", "--scene", root, "--auto"]) == 0
    assert cli.main(["web", "--scene", root, "--splat-high", "40000", "--splat-low", "15000",
                     "--keep-build"]) == 0

    m = json.loads(paths.manifest.read_text())
    assert m["frame"]["up"] == "+y" and [f["id"] for f in m["floors"]] == [0, 1]
    tiers = {t["id"]: t for t in m["assets"]["splats"]}
    assert tiers["high"]["count"] <= 40000 and tiers["low"]["count"] <= 15000
    assert tiers["high"]["shDegree"] == 1 and tiers["low"]["shDegree"] == 0
    coll = trimesh.load(str(paths.web / "collision.glb"), force="mesh")
    assert len(coll.faces) > 100

    # The .spz must be in the same frame as our world PLY (no silent axis flips).
    raw = gzip.decompress((paths.web / "splat_low.spz").read_bytes())
    magic, ver, n, sh, frac = struct.unpack("<IIIBB", raw[:14])
    assert magic == 0x5053474E and ver == 3 and sh == 0 and n == tiers["low"]["count"]
    p = np.frombuffer(raw, np.uint8, n * 9, 16).reshape(n, 3, 3).astype(np.int32)
    v = p[..., 0] | (p[..., 1] << 8) | (p[..., 2] << 16)
    pos = np.where(v & 0x800000, v - (1 << 24), v) / float(1 << frac)
    ref = load_gaussians(paths.web_build / "splat_low.ply").means
    for axis in range(3):
        assert np.abs(np.sort(pos[:, axis]) - np.sort(ref[:, axis])).max() < 1e-3
    lo, hi = np.array(m["bounds"]["min"]), np.array(m["bounds"]["max"])
    assert np.all(pos.min(0) >= lo - 0.8) and np.all(pos.max(0) <= hi + 0.8)


def test_train_command_and_flag_filtering(tmp_path):
    cmd = build_command(tmp_path / "py", tmp_path / "t.py", tmp_path / "d", tmp_path / "r", "8gb")
    assert cmd[2] == "mcmc" and "--strategy.cap-max" in cmd and "1200000" in cmd
    help_text = ("--data-dir STR --data-factor INT --result-dir STR --max-steps INT --strategy.cap-max INT "
                 "--sh-degree INT --save-ply --ply-steps --save-steps --eval-steps --test-every --packed "
                 "--disable-viewer")
    kept = filter_supported(cmd, help_text)
    assert "--disable_video" not in kept and "--packed" in kept
    i = kept.index("--eval_steps")
    assert kept[i + 1] == "-1"


def test_colmap_dry_run(tmp_path, capsys):
    root = tmp_path / "scene"
    (root / "frames" / "images").mkdir(parents=True)
    assert cli.main(["colmap", "--scene", str(root), "--dry-run"]) == 0
    out = capsys.readouterr().out
    for step in ("feature_extractor", "exhaustive_matcher", "mapper", "image_undistorter"):
        assert step in out


def test_capture_dir_layout():
    assert (CAPTURE_DIR / "pyproject.toml").exists()
