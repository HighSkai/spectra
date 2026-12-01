"""Posed-capture import: synthetic iPhone-style exports with known ground truth."""

import json
import zipfile

import numpy as np
import pytest
from scipy.spatial import cKDTree

from spectra_capture import posed, synth
from spectra_capture.geometry import Similarity, quat_to_rotmat
from spectra_capture.paths import ScenePaths
from spectra_capture.tools import ToolError
from spectra_capture.train import (_GSPLAT_INSTANTIATIONS, build_command, dataset_for, msvc_cl_flags,
                                   patch_gsplat_instantiations, patch_gsplat_source, patch_pycolmap_source)

FRAMES = 36


@pytest.fixture(scope="module")
def export(tmp_path_factory):
    d = tmp_path_factory.mktemp("export") / "Living room"
    synth.make_posed_export(d, frames=FRAMES, size=(128, 96))
    return d


def _true_centres(paths: ScenePaths) -> np.ndarray:
    info = json.loads(paths.world_info.read_text(encoding="utf-8"))
    world_from_true = Similarity.from_json(info["transform"]) @ synth.CAPTURE_FROM_WORLD
    return world_from_true.apply(np.array([m[:3, 3] for m in synth.demo_camera_path(FRAMES)]))


def test_import_puts_cameras_in_the_world_frame(export, tmp_path):
    paths = ScenePaths(tmp_path / "proj")
    s = posed.import_capture(paths, export)
    assert s["format"] == "3d Scanner App" and s["axes"] == "opengl" and s["layout"] == "row-major"
    assert s["registration"]["fitness"] > 0.95 and s["registration"]["rmse_m"] < 0.003

    cams = posed.read_cameras_bin(paths.posed_sparse / "cameras.bin")
    imgs = posed.read_images_bin(paths.posed_sparse / "images.bin")
    pts = posed.read_points3d_bin(paths.posed_sparse / "points3D.bin")
    assert len(cams) == len(imgs) == s["frames_used"] and len(pts) == s["points"]
    assert all(c[0] == posed.PINHOLE for c in cams.values())
    assert sorted(p.name for p in paths.posed_images.iterdir()) == sorted(i[3] for i in imgs.values())

    centres = np.array([-quat_to_rotmat(q).T @ t for q, t, _, _ in imgs.values()])
    d, _ = cKDTree(_true_centres(paths)).query(centres)
    assert d.max() < 0.002  # camera positions to 2 mm

    # LiDAR points land on the world mesh
    mesh_pts = np.asarray(__import__("trimesh").load(str(paths.world_mesh_glb), force="mesh").sample(200_000))
    dd, _ = cKDTree(mesh_pts).query(pts[::50])
    assert np.median(dd) < 0.05


def test_column_major_zip_and_rerun(export, tmp_path):
    col = tmp_path / "col"
    synth.make_posed_export(col, frames=FRAMES, size=(128, 96), layout="column-major")
    archive = tmp_path / "export.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for f in col.iterdir():
            z.write(f, f"Scan 01/{f.name}")
    paths = ScenePaths(tmp_path / "proj")
    s = posed.import_capture(paths, archive)
    assert s["layout"] == "column-major" and s["registration"]["rmse_m"] < 0.003
    again = posed.import_capture(paths, None)  # re-run on what's already in the project
    assert again["frames_used"] == s["frames_used"]


def test_detects_wrong_axes(export, tmp_path):
    cap = posed.read_capture(export)
    for f in cap.frames:  # pretend the app stored OpenCV axes
        f.c2w = f.c2w @ posed.GL_TO_CV
    depths = [posed.load_depth(f, 0.001) for f in cap.frames]
    axes, scores = posed.detect_axes(cap, depths)
    assert axes == "opencv"
    assert scores["opencv"]["median_error_m"] < 0.01 < scores["opengl"]["median_error_m"]


def test_unzip_refuses_escapes(tmp_path):
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../evil.txt", "x")
    with pytest.raises(ToolError):
        posed.safe_extract(bad, tmp_path / "out")
    assert not (tmp_path / "evil.txt").exists()


def test_without_a_mesh_builds_one_from_depth(export, tmp_path):
    src = tmp_path / "nomesh"
    src.mkdir()
    for f in export.iterdir():
        if f.suffix != ".obj":
            (src / f.name).write_bytes(f.read_bytes())
    s = posed.import_capture(ScenePaths(tmp_path / "p"), src)
    assert s["mesh"].endswith(posed.FUSED_MESH) and s["mesh_fused"]["triangles"] > 10_000
    assert s["registration"]["rmse_m"] < 0.006
    # no mesh and no depth: nothing to measure on
    for f in src.glob("depth_*"):
        f.unlink()
    with pytest.raises(ToolError, match="mesh"):
        posed.import_capture(ScenePaths(tmp_path / "q"), src)


def test_matrix_layouts():
    M = np.eye(4)
    M[:3, 3] = [1, 2, 3]
    rows, layout = posed.as_matrices(np.array([M.ravel(), M.ravel()]))
    assert layout == "row-major" and np.allclose(rows[0], M)
    cols, layout = posed.as_matrices(np.array([M.T.ravel()]))
    assert layout == "column-major" and np.allclose(cols[0], M)
    K = np.array([[500, 0, 320], [0, 500, 240], [0, 0, 1.0]])
    assert np.allclose(posed.as_intrinsics(K.ravel()), K)
    assert np.allclose(posed.as_intrinsics(K.T.ravel()), K)


def test_training_uses_phone_poses_in_metres(export, tmp_path):
    paths = ScenePaths(tmp_path / "proj")
    posed.import_capture(paths, export)
    data, metric = dataset_for(paths)
    assert data == paths.posed and metric
    cmd = build_command(tmp_path / "py", tmp_path / "t.py", data, tmp_path / "out", "quick", metric=metric)
    assert "--no-normalize-world-space" in cmd


def test_pycolmap_patch():
    src = ("INVALID = np.uint64(-1)\nn = struct.unpack('L', f.read(8))[0]\n"
           "a = struct.unpack('IiLL', f.read(24))\nfid.write(struct.pack('L', 3))\n")
    out, n = patch_pycolmap_source(src)
    assert n == 4 and "'L'" not in out and "uint64(-1)" not in out
    assert patch_pycolmap_source(out)[1] == 0  # idempotent


def test_windows_build_fixes():
    src = '        opt_level = "-O3"\r\n        extra_cflags = [opt_level, "-Wno-attributes"]\r\n'  # CRLF checkout
    out, n = patch_gsplat_source(src)
    assert n == 1 and 'os.name != "nt" else ["/O2"]' in out
    assert patch_gsplat_source(out)[1] == 0  # idempotent
    assert msvc_cl_flags("") == "/Zc:preprocessor"
    assert msvc_cl_flags("/W3 /Zc:preprocessor") == "/W3 /Zc:preprocessor"


def test_gsplat_instantiation_fix():
    src = ("void f(const at::Tensor v_means2d) {}\r\n#define __INS__(CDIM) \\\r\n"
           "    const at::optional<at::Tensor> v_means2d_abs, \\\r\n    const at::Tensor v_means2d, \\\r\n"
           "    const at::Tensor v_densify \\\r\n#undef __INS__\r\n")
    out, n = patch_gsplat_instantiations(src, _GSPLAT_INSTANTIATIONS["RasterizeToPixels2DGSBwd.cu"])
    assert n == 2
    assert "void f(const at::Tensor v_means2d)" in out  # outside the macro: untouched
    assert "const at::optional<at::Tensor> v_means2d_abs" in out and "    at::Tensor v_densify" in out
    assert patch_gsplat_instantiations(out, _GSPLAT_INSTANTIATIONS["RasterizeToPixels2DGSBwd.cu"])[1] == 0


def test_training_falls_back_when_the_gpu_runs_out_of_memory(tmp_path):
    import sys

    from spectra_capture.train import attempts, run_trainer

    plan = attempts("8gb", 1, 1600, None, None)
    assert [(a["preset"], a["factor"]) for a in plan] == [("8gb", 1), ("8gb", 2), ("6gb", 2)]
    assert [(a["preset"], a["factor"]) for a in attempts("8gb", 1, 384, None, None)] == [("8gb", 1), ("6gb", 1)]
    assert len(attempts("quick", 1, 384, None, None)) == 1
    # the trainer's output passes through, and a CUDA out-of-memory error is recognised
    oom = [sys.executable, "-c", "import sys; print('step 1'); "
           "sys.exit('torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.86 GiB')"]
    assert run_trainer(oom, tmp_path, None) == (1, True)
    assert run_trainer([sys.executable, "-c", "print('done')"], tmp_path, None) == (0, False)


def test_training_stops_when_it_falls_apart(tmp_path):
    import sys

    import pytest as _pytest

    from spectra_capture.train import Collapsed, run_trainer

    lines = "".join(f"Step {s}: Relocated {r} GSs.\nStep {s}: Added 0 GSs. Now having 1000 GSs.\n"
                    for s, r in ((2900, 900), (3000, 20), (3100, 600), (3200, 650), (3300, 700), (3400, 800),
                                 (3500, 900), (3600, 950)))
    script = f"import sys, time; sys.stdout.write({lines!r}); sys.stdout.flush(); time.sleep(30)"
    with _pytest.raises(Collapsed, match="step 3500"):
        run_trainer([sys.executable, "-c", script], tmp_path, None)
    healthy = "".join(f"Step {s}: Relocated 30 GSs.\nNow having 1000 GSs.\n" for s in range(3000, 4000, 100))
    assert run_trainer([sys.executable, "-c", f"print({healthy!r})"], tmp_path, None) == (0, False)


FAKE_TRAINER = """
import sys
from pathlib import Path
args = sys.argv[1:]
if "--help" in args:
    print("--data-dir --data-factor --result-dir --max-steps --strategy.cap-max --sh-degree --save-ply --ply-steps "
          "--save-steps --eval-steps --test-every --packed --disable-video --disable-viewer --no-normalize-world-space")
    sys.exit(0)
opt = lambda k: args[args.index(k) + 1]
data, factor = Path(opt("--data_dir")), int(opt("--data_factor"))
if factor == 1:
    print("torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.86 GiB")
    sys.exit(1)
assert (data / f"images_{factor}").is_dir(), "gsplat needs the smaller photos to exist"
ply = Path(opt("--result_dir")) / "ply" / ("point_cloud_" + opt("--max_steps") + ".ply")
ply.parent.mkdir(parents=True, exist_ok=True)
ply.write_bytes(b"ply")
"""


def test_training_retries_with_half_size_photos(tmp_path):
    """The whole retry loop, with a stand-in trainer that runs out of memory on full-size photos."""
    import sys

    from PIL import Image

    from pathlib import Path

    from spectra_capture.train import train

    gsplat = tmp_path / "gsplat"
    (gsplat / "examples").mkdir(parents=True)
    (gsplat / "examples" / "simple_trainer.py").write_text(FAKE_TRAINER, encoding="utf-8")
    paths = ScenePaths(tmp_path / "scene")
    (paths.posed_sparse).mkdir(parents=True)
    (paths.posed_sparse / "images.bin").write_bytes(b"")
    paths.posed_images.mkdir(parents=True)
    for k in range(3):
        Image.new("RGB", (1600, 1200), (k * 60, 90, 120)).save(paths.posed_images / f"{k + 1:05d}.jpg")
    out = train(paths, preset="8gb", python=Path(sys.executable), gsplat_dir=gsplat, max_steps=10)
    assert out == paths.train_splat and out.read_bytes() == b"ply"
    half = sorted((paths.posed / "images_2").glob("*.png"))
    assert len(half) == 3 and Image.open(half[0]).size == (800, 600)
    assert '"2"' in (paths.train / "command.json").read_text(encoding="utf-8")  # the attempt that worked
