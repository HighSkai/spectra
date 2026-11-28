import numpy as np

from spectra_capture import meshprep, synth


def test_raw_scan_is_normalised_to_world(world):
    mesh, info, _, _ = world
    assert info.up == "+z" and info.units == "cm"
    lo, hi = mesh.bounds
    size = hi - lo
    # 12 m along X, 8 m along Z, ~5.6 m tall; ground floor at y=0, centred footprint
    assert np.allclose(size[[0, 2]], [12.0, 8.0], atol=0.02)
    assert abs(lo[1]) < 0.02 and abs(lo[0] + hi[0]) < 0.02 and abs(lo[2] + hi[2]) < 0.02


def test_floors_and_ceilings(world):
    _, info, _, _ = world
    assert [f.index for f in info.floors] == [0, 1]
    assert abs(info.floors[0].elevation) < 0.01 and abs(info.floors[1].elevation - 3.0) < 0.02
    assert abs(info.floors[0].ceiling - 2.7) < 0.02 and abs(info.floors[1].ceiling - 5.6) < 0.02
    assert meshprep.story_height_warning(info.floors) is None


def test_gltf_up_axis_is_kept(tmp_path):
    house = synth.house_mesh()
    path = tmp_path / "house.glb"
    house.export(str(path))
    loaded = meshprep.load_mesh(path)
    _, info = meshprep.normalize_mesh(loaded, str(path), is_gltf=True)
    assert info.up == "+y" and info.units == "m"
    assert abs(info.yaw_deg) < 0.5 or abs(info.yaw_deg - 180) < 0.5
