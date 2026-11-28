import numpy as np
import pytest

from spectra_capture.gaussians import Gaussians
from spectra_capture.geometry import (Similarity, axis_rotations24, quat_mul, quat_to_rotmat,
                                      random_rotation, rotation_angle_deg, rotmat_to_quat, umeyama)
from spectra_capture.sh import band_rotation, eval_sh_color, rotate_sh


@pytest.mark.parametrize("degree", [1, 2, 3])
def test_sh_rotation_preserves_view_dependent_colour(rng, degree):
    n, k = 300, (degree + 1) ** 2 - 1
    sh0, shN = rng.normal(size=(n, 3)), rng.normal(size=(n, k, 3))
    R = random_rotation(rng)
    d = rng.normal(size=(n, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    before = eval_sh_color(sh0, shN, d)
    after = eval_sh_color(sh0, rotate_sh(shN, R), d @ R.T)  # same colour seen from the rotated direction
    assert np.abs(before - after).max() < 1e-9


def test_band_rotation_is_orthogonal(rng):
    R = random_rotation(rng)
    for band in (1, 2, 3):
        D = band_rotation(R, band)
        assert np.allclose(D @ D.T, np.eye(2 * band + 1), atol=1e-9)


def test_quaternion_roundtrip_and_product(rng):
    Ra, Rb = random_rotation(rng), random_rotation(rng)
    qa, qb = rotmat_to_quat(Ra), rotmat_to_quat(Rb)
    assert np.allclose(quat_to_rotmat(qa), Ra, atol=1e-9)
    assert np.allclose(quat_to_rotmat(quat_mul(qa, qb)), Ra @ Rb, atol=1e-9)
    for M in axis_rotations24():  # exercises every branch of the matrix -> quaternion conversion
        assert np.allclose(quat_to_rotmat(rotmat_to_quat(M)), M, atol=1e-9)


def test_similarity_compose_and_inverse(rng):
    a = Similarity(2.5, random_rotation(rng), rng.normal(size=3))
    b = Similarity(0.3, random_rotation(rng), rng.normal(size=3))
    p = rng.normal(size=(50, 3))
    assert np.allclose((a @ b).apply(p), a.apply(b.apply(p)))
    assert np.allclose(a.inverse().apply(a.apply(p)), p)
    back = Similarity.from_matrix(a.matrix())
    assert np.isclose(back.s, a.s) and np.allclose(back.R, a.R) and np.allclose(back.t, a.t)


def test_umeyama_recovers_similarity(rng):
    gt = Similarity(3.7, random_rotation(rng), [1.0, -2.0, 0.5])
    src = rng.normal(size=(100, 3))
    est = umeyama(src, gt.apply(src))
    assert np.isclose(est.s, gt.s) and rotation_angle_deg(est.R, gt.R) < 1e-6
    assert np.allclose(est.t, gt.t)


def test_gaussian_transform_moves_covariance_correctly(rng):
    n = 64
    q = rng.normal(size=(n, 4))
    g = Gaussians(rng.normal(size=(n, 3)), np.log(rng.uniform(0.01, 0.2, (n, 3))), q, rng.normal(size=n),
                  rng.normal(size=(n, 3)), rng.normal(size=(n, 15, 3)))
    sim = Similarity(1.8, random_rotation(rng), [0.2, 0.4, -1.0])
    h = g.transformed(sim)
    assert np.allclose(h.means, sim.apply(g.means), atol=1e-5)
    expected = sim.s ** 2 * np.einsum("ij,njk,lk->nil", sim.R, g.covariances(), sim.R)
    assert np.allclose(h.covariances(), expected, rtol=1e-4, atol=1e-8)
    assert np.allclose(h.opacity_logits, g.opacity_logits)
    assert np.allclose(h.sh0, g.sh0)
