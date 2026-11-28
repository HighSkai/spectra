import json

import numpy as np
import pytest

from spectra_capture import align as A
from spectra_capture.geometry import rotation_angle_deg


def _expected(scene, info):
    """splat frame -> normalised world frame, from the generator's ground truth."""
    return info.transform @ scene.raw_from_world @ scene.world_from_splat


def _assert_close(est, gt, rot_deg=0.3, scale_rel=0.005, trans_m=0.03):
    assert rotation_angle_deg(est.R, gt.R) < rot_deg
    assert abs(est.s / gt.s - 1) < scale_rel
    assert np.linalg.norm(est.t - gt.t) < trans_m


def test_auto_alignment_recovers_ground_truth(scene, world):
    _, info, pts, normals = world
    res = A.align(scene.splat, pts, normals, points_file=None, auto=True)
    _assert_close(res.sim, _expected(scene, info))
    assert res.verdict == "good" and res.coverage > 0.8


def test_point_pairs_then_icp(scene, world, tmp_path, rng):
    _, info, pts, normals = world
    gt = _expected(scene, info)
    world_pts = np.array([[-5.5, 0.0, -3.5], [5.5, 2.6, 3.5], [-5.5, 2.0, 3.8], [0.5, 4.0, -3.9]])
    splat_pts = gt.inverse().apply(world_pts)
    noisy = world_pts + rng.normal(0, 0.06, world_pts.shape)  # ~6 cm picking error
    pairs = [{"label": f"p{i}", "splat": s.tolist(), "mesh": m.tolist()} for i, (s, m) in
             enumerate(zip(splat_pts, noisy))]
    f = tmp_path / "points.json"
    f.write_text(json.dumps({"pairs": pairs}))
    res = A.align(scene.splat, pts, normals, points_file=f, auto=False)
    assert res.method == "points+icp"
    _assert_close(res.sim, gt)


def test_collinear_points_are_rejected(tmp_path):
    pairs = [{"splat": [i, 0, 0], "mesh": [i, 0, 0]} for i in range(4)]
    f = tmp_path / "p.json"
    f.write_text(json.dumps({"pairs": pairs}))
    with pytest.raises(ValueError, match="collinear"):
        A.load_point_pairs(f)


def test_transform_file_roundtrip(scene, world, tmp_path):
    _, info, pts, normals = world
    res = A.align(scene.splat, pts, normals, points_file=None, auto=True)
    out = tmp_path / "transform.json"
    A.write_transform(out, res, tmp_path / "s.ply", tmp_path / "m.glb")
    back = A.load_transform(out)
    assert np.allclose(back.matrix(), res.sim.matrix())
    data = json.loads(out.read_text())
    assert data["from"] == "splat" and data["to"] == "world" and data["metrics"]["verdict"] == "good"
