"""Demo scene only: add the synthetic house's rooms to scenes/<scene>/web/scene.json.

The rooms are known in the generator's frame, so they are mapped through the
recorded transforms (generator -> raw scan -> normalised world) and merged into
the manifest. Real scenes get their rooms from the viewer's room editor instead.

usage: python scripts/demo_rooms.py [scene-folder]   (default: ../scenes/demo)
"""

import json
import sys
from pathlib import Path

import numpy as np

from spectra_capture.geometry import Similarity
from spectra_capture.synth import DEMO_ROOMS

scene = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "scenes" / "demo"
world = json.loads((scene / "world" / "mesh_world.json").read_text())
truth = json.loads((scene / "raw" / "ground_truth.json").read_text())
to_world = Similarity.from_json(world["transform"]) @ Similarity.from_json(truth["raw_from_world"])
manifest_path = scene / "web" / "scene.json"
manifest = json.loads(manifest_path.read_text())

rooms = []
for i, (name, floor, x0, x1, z0, z1) in enumerate(DEMO_ROOMS):
    corners = np.array([[x0, 0, z0], [x1, 0, z0], [x1, 0, z1], [x0, 0, z1]], dtype=float)
    p = to_world.apply(corners)
    rooms.append({"id": f"demo-{i}", "name": name, "floor": floor,
                  "polygon": [[round(float(x), 3), round(float(z), 3)] for x, _, z in p]})
manifest["rooms"] = rooms
manifest_path.write_text(json.dumps(manifest, indent=2))
print(f"wrote {len(rooms)} rooms to {manifest_path}")
