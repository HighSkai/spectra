"""Stray Scanner exports and meshes built from depth: a synthetic Stray export of the demo living
room (video, depth, confidence, odometry) with known ground truth, and surface extraction on an
exact signed distance field."""

import json

import numpy as np
import pytest
from PIL import Image
from scipy.spatial import cKDTree

from spectra_capture import fusion, posed, stray, synth
from spectra_capture.geometry import Similarity, quat_to_rotmat, rotmat_to_quat
from spectra_capture.paths import ScenePaths
from spectra_capture.tools import ToolError

FRAMES = 40


def make_stray_export(src, dest) -> None:
    """Turn a synthetic 3d Scanner App export into Stray Scanner's layout (poses in OpenCV axes, like the app)."""
    import av

    dest.mkdir(parents=True)
    (dest / "depth").mkdir()
    (dest / "confidence").mkdir()
    metas = sorted(src.glob("frame_*.json"))
    rows = []
    with av.open(str(dest / "rgb.mp4"), "w") as out:
        first = Image.open(src / "frame_00000.jpg")
        vs = out.add_stream("mpeg4", rate=30)
        vs.width, vs.height = first.size
        vs.pix_fmt = "yuv420p"
        vs.bit_rate = 20_000_000
        for n, m in enumerate(metas):
            d = json.loads(m.read_text(encoding="utf-8"))
            K = np.array(d["intrinsics"]).reshape(3, 3)
            c2w = np.array(d["cameraPoseARFrame"]).reshape(4, 4) @ posed.GL_TO_CV
            w, x, y, z = rotmat_to_quat(c2w[:3, :3])
            rows.append(f"{n / 30:.6f}, {n:06d}, {c2w[0, 3]}, {c2w[1, 3]}, {c2w[2, 3]}, {x}, {y}, {z}, {w}, "
                        f"{K[0, 0]}, {K[1, 1]}, {K[0, 2]}, {K[1, 2]}, , ")
            img = Image.open(src / f"frame_{n:05d}.jpg").convert("RGB")
            for packet in vs.encode(av.VideoFrame.from_image(img)):
                out.mux(packet)
            (dest / "depth" / f"{n:06d}.png").write_bytes((src / f"depth_{n:05d}.png").read_bytes())
            (dest / "confidence" / f"{n:06d}.png").write_bytes((src / f"conf_{n:05d}.png").read_bytes())
        for packet in vs.encode():
            out.mux(packet)
    head = "timestamp, frame, x, y, z, qx, qy, qz, qw, fx, fy, cx, cy, distortion_center_x, distortion_center_y"
    (dest / "odometry.csv").write_text("\n".join([head, *rows]) + "\n", encoding="utf-8")
    np.savetxt(dest / "camera_matrix.csv", K, delimiter=", ")


@pytest.fixture(scope="module")
def export(tmp_path_factory):
    base = tmp_path_factory.mktemp("stray")
    synth.make_posed_export(base / "src", frames=FRAMES, size=(160, 120))
    make_stray_export(base / "src", base / "Stray" / "a1b2c3d4e5")
    return base / "Stray"


def test_odometry_formats(tmp_path):
    new = tmp_path / "new.csv"
    new.write_text("timestamp, frame, x, y, z, qx, qy, qz, qw, fx, fy, cx, cy, distortion_center_x, distortion_center_y\n"
                   "1.0, 000000, 0.1, 0.2, 0.3, 0, 0, 0, 1, 1400, 1401, 960, 720, , \n"
                   "1.1, 000001, 0.1, 0.2, nan, 0, 0, 0, 1, 1400, 1401, 960, 720, , \n", encoding="utf-8")
    odo = stray.read_odometry(new)
    assert list(odo) == [0]  # the unreadable row is skipped
    c2w, K = odo[0]
    assert np.allclose(c2w[:3, 3], [0.1, 0.2, 0.3]) and np.allclose(c2w[:3, :3], np.eye(3))
    assert K[0, 0] == 1400 and K[1, 1] == 1401 and K[1, 2] == 720
    old = tmp_path / "old.csv"
    old.write_text("timestamp, frame, x, y, z, qx, qy, qz, qw\n2.0, 7, 1, 2, 3, 0.7071068, 0, 0, 0.7071068\n",
                   encoding="utf-8")
    c2w, K = stray.read_odometry(old)[7]
    assert K is None and np.allclose(c2w[:3, :3], quat_to_rotmat(np.array([0.7071068, 0.7071068, 0, 0])))
    assert abs(stray.rotation_deg(np.eye(4), c2w) - 90) < 1e-3


def test_import_builds_the_mesh_and_places_the_cameras(export, tmp_path):
    paths = ScenePaths(tmp_path / "proj")
    s = posed.import_capture(paths, export)
    assert s["format"] == "Stray Scanner" and s["axes"] == "opencv"
    assert s["mesh_fused"]["triangles"] > 10_000
    assert s["registration"]["fitness"] > 0.75 and s["registration"]["rmse_m"] < 0.006

    # the fused mesh lies on the true house surfaces (capture frame): point-to-plane distance
    fused = posed.Path(s["mesh"])
    import trimesh

    got = trimesh.load(str(fused), force="mesh")
    truth = synth.house_mesh()
    truth.apply_transform(synth.CAPTURE_FROM_WORLD.matrix())
    pts, fidx = trimesh.sample.sample_surface(truth, 600_000, seed=1)
    tree = cKDTree(pts)
    v = np.asarray(got.vertices)[::5]
    _, j = tree.query(v)
    dist = np.abs(((v - pts[j]) * truth.face_normals[fidx[j]]).sum(1))
    assert np.median(dist) < 0.004 and np.percentile(dist, 90) < 0.015

    # camera positions in the world frame, against the path they were rendered from
    info = json.loads(paths.world_info.read_text(encoding="utf-8"))
    world_from_true = Similarity.from_json(info["transform"]) @ synth.CAPTURE_FROM_WORLD
    true_centres = world_from_true.apply(np.array([m[:3, 3] for m in synth.demo_camera_path(FRAMES)]))
    imgs = posed.read_images_bin(paths.posed_sparse / "images.bin")
    centres = np.array([-quat_to_rotmat(q).T @ t for q, t, _, _ in imgs.values()])
    d, _ = cKDTree(true_centres).query(centres)
    assert len(imgs) == s["frames_used"] >= 20 and d.max() < 0.005
    # a re-run finds the export already in the project, and builds the mesh again
    again = posed.import_capture(paths, None)
    assert again["frames_used"] == s["frames_used"]


def test_without_depth_or_mesh(export, tmp_path):
    src = tmp_path / "x"
    src.mkdir()
    for f in ("odometry.csv", "rgb.mp4", "camera_matrix.csv"):
        (src / f).write_bytes((export / "a1b2c3d4e5" / f).read_bytes())
    with pytest.raises(ToolError, match="depth"):
        posed.import_capture(ScenePaths(tmp_path / "p"), src)


def test_surface_nets_on_a_sphere():
    g = fusion.TSDF(np.array([-1.0, -1, -1]), np.array([1.0, 1, 1]), 0.02)
    ijk = np.stack(np.unravel_index(np.arange(np.prod(g.shape)), g.shape), 1)
    r = np.linalg.norm(g.origin + (ijk + 0.5) * g.voxel, axis=1)
    g.tsdf[:] = np.clip((r - 0.6) / g.trunc, -1, 1).astype(np.float16)
    g.weight[:] = 10
    m = g.extract()
    assert m.is_watertight
    assert np.abs(np.linalg.norm(m.vertices, axis=1) - 0.6).max() < 0.001  # sub-millimetre at 2 cm voxels
    assert ((m.face_normals * m.triangles_center).sum(1) > 0).all()        # normals point into free space
    # voxels nothing saw stay out of the mesh: only the observed half of the sphere is extracted
    g.weight.reshape(g.shape)[: g.shape[0] // 2] = 0
    half = g.extract()
    assert 0 < len(half.faces) < 0.6 * len(m.faces) and half.vertices[:, 0].min() > -0.05


def test_drift_correction_puts_drifted_cameras_back(tmp_path):
    from spectra_capture.drift import _rot

    frames = 60
    synth.make_posed_export(tmp_path / "src", frames=frames, size=(160, 120))
    truth = {}
    for m in sorted((tmp_path / "src").glob("frame_*.json")):  # drift growing to 6 cm and 1 degree of heading
        d = json.loads(m.read_text(encoding="utf-8"))
        n = int(m.stem.split("_")[1])
        f = n / (frames - 1)
        D = np.eye(4)
        D[:3, :3] = _rot(np.array([0, np.radians(1.0) * f, 0]))
        D[:3, 3] = np.array([0.05, 0.01, -0.035]) * f
        c2w = np.array(d["cameraPoseARFrame"]).reshape(4, 4)
        truth[n] = c2w[:3, 3].copy()
        d["cameraPoseARFrame"] = (D @ c2w).ravel().tolist()
        m.write_text(json.dumps(d), encoding="utf-8")
    make_stray_export(tmp_path / "src", tmp_path / "scan")
    cap = stray.read_stray(tmp_path / "scan", tmp_path / "frames")

    def error(frames):
        return np.array([np.linalg.norm(f.c2w[:3, 3] - truth[int(f.name)]) for f in frames])

    before = error(cap.depth_frames)
    photos_before = [f.c2w.copy() for f in cap.frames]
    fixed, info = posed.correct_tracking_drift(cap.depth_frames, posed.AXES["opencv"], 0.001, up=np.array([0, 1.0, 0]))
    after = error(fixed)
    assert np.median(before) > 0.04 and before.max() > 0.1
    assert np.median(after) < 0.015 and after.max() < 0.03, (np.median(after), after.max(), info)
    assert info["max_turn_deg"] > 0.5
    # heading only: the phone's tilt doesn't drift (ARKit keeps gravity), so no correction may tilt a frame
    assert all(abs(g.c2w[1, 1] - f.c2w[1, 1]) < 1e-9 for f, g in zip(cap.depth_frames, fixed))
    # the corrections are for the mesh: the frames themselves (and the photos) keep the phone's poses
    assert np.allclose(error(cap.depth_frames), before)
    assert all(np.array_equal(f.c2w, c) for f, c in zip(cap.frames, photos_before))
