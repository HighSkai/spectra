import numpy as np
import pytest

from spectra_capture import meshprep, synth


@pytest.fixture(scope="session")
def scene():
    return synth.make_scene(seed=11, splat_count=50_000)


@pytest.fixture(scope="session")
def world(scene):
    """The raw scan normalised into the world frame, plus surface samples."""
    mesh, info = meshprep.normalize_mesh(scene.raw_mesh, "synthetic")
    pts, normals = meshprep.sample_surface(mesh, 120_000)
    return mesh, info, pts, normals


@pytest.fixture
def rng():
    return np.random.default_rng(1234)
