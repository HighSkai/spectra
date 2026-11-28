import numpy as np

from spectra_capture import plyio
from spectra_capture.gaussians import Gaussians, load_gaussians, save_gaussians


def _random_gaussians(rng, n=40, degree=3):
    k = (degree + 1) ** 2 - 1
    return Gaussians(rng.normal(size=(n, 3)), rng.normal(size=(n, 3)), rng.normal(size=(n, 4)),
                     rng.normal(size=n), rng.normal(size=(n, 3)), rng.normal(size=(n, k, 3)))


def test_roundtrip(tmp_path, rng):
    g = _random_gaussians(rng)
    save_gaussians(tmp_path / "a.ply", g)
    h = load_gaussians(tmp_path / "a.ply")
    for f in ("means", "log_scales", "quats", "opacity_logits", "sh0", "shN"):
        assert np.array_equal(getattr(g, f), getattr(h, f))
    assert plyio.ply_element_count(tmp_path / "a.ply") == len(g)


def test_f_rest_is_channel_major_like_gsplat(tmp_path, rng):
    """gsplat/INRIA write all red SH coefficients, then green, then blue."""
    g = _random_gaussians(rng, n=3, degree=1)
    save_gaussians(tmp_path / "b.ply", g)
    v = plyio.read_ply(tmp_path / "b.ply")["vertex"]
    names = [n for n in v.dtype.names if n.startswith("f_rest_")]
    assert names == [f"f_rest_{i}" for i in range(9)]
    # f_rest_0..2 = red channel of coefficients 1..3, f_rest_3..5 = green ...
    assert np.allclose(v["f_rest_1"], g.shN[:, 1, 0])
    assert np.allclose(v["f_rest_3"], g.shN[:, 0, 1])
    assert np.allclose(v["f_rest_8"], g.shN[:, 2, 2])
    order = list(v.dtype.names)
    assert order[:3] == ["x", "y", "z"] and order[-4:] == ["rot_0", "rot_1", "rot_2", "rot_3"]


def test_sh_degree_reduction(rng):
    g = _random_gaussians(rng, degree=3)
    assert g.with_sh_degree(1).shN.shape[1] == 3
    assert g.with_sh_degree(0).shN.shape[1] == 0
    assert g.with_sh_degree(5).sh_degree == 3
