from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from spectra_server.config import REPO_DIR, Settings
from spectra_server.db import Database
from spectra_server.hub import Hub
from spectra_server.oui import OuiTable
from spectra_server.scene import House

DEMO = REPO_DIR / "scenes" / "demo" / "web" / "scene.json"


class FakeClock:
    def __init__(self, t: float = 1_800_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> float:
        self.t += dt
        return self.t


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def scenes(tmp_path) -> Path:
    """A private copy of the demo scene's manifest, so tests can rewrite rooms."""
    root = tmp_path / "scenes"
    web = root / "demo" / "web"
    web.mkdir(parents=True)
    shutil.copy(DEMO, web / "scene.json")
    (web / "mesh.glb").write_bytes(b"glTF-test")
    (root / "demo" / "raw").mkdir()
    (root / "demo" / "raw" / "secret.ply").write_bytes(b"private scan")
    return root


@pytest.fixture
def settings(tmp_path, scenes) -> Settings:
    s = Settings()
    s.data_dir = tmp_path / "data"
    s.scenes_dir = scenes
    s.scene = "demo"
    s.learning_s = 0.0
    s.key = "test-pairing-key-123"
    s.viewer_dist = None
    return s


@pytest.fixture
def house(scenes) -> House:
    return House.from_manifest(json.loads((scenes / "demo" / "web" / "scene.json").read_text()))


@pytest.fixture
def oui() -> OuiTable:
    t = OuiTable()
    t.prefixes.update({"f0ee7a": "Apple", "d48afc": "Espressif", "7828ca": "Sonos"})
    return t


@pytest.fixture
def hub(settings, house, oui, clock, tmp_path):
    db = Database(tmp_path / "hub.db")
    h = Hub(settings, db, house, oui, clock)
    h.published = []
    original = h.publish

    def capture(msg):
        h.published.append(msg)
        original(msg)

    h.publish = capture
    yield h
    db.close()
