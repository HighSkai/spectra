"""The house as the backend sees it: floors, rooms and bounds from the viewer's scene.json."""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


@dataclass
class Floor:
    id: int
    name: str
    elevation: float
    ceiling: float


@dataclass
class Room:
    id: str
    name: str
    floor: int
    polygon: list[tuple[float, float]]

    @property
    def area(self) -> float:
        return abs(polygon_area(self.polygon))

    @property
    def centroid(self) -> tuple[float, float]:
        return polygon_centroid(self.polygon)

    def contains(self, x: float, z: float) -> bool:
        return point_in_polygon(x, z, self.polygon)


@dataclass
class House:
    name: str = "none"
    floors: list[Floor] = field(default_factory=list)
    rooms: list[Room] = field(default_factory=list)
    bounds: tuple[tuple[float, float, float], tuple[float, float, float]] | None = None

    @classmethod
    def from_manifest(cls, manifest: dict) -> House:
        floors = [Floor(int(f["id"]), str(f.get("name", f"Floor {f['id']}")), float(f["elevation"]),
                        float(f.get("ceiling", float(f["elevation"]) + 2.6))) for f in manifest.get("floors", [])]
        rooms = [Room(str(r["id"]), str(r["name"]), int(r["floor"]),
                      [(float(p[0]), float(p[1])) for p in r["polygon"]]) for r in manifest.get("rooms", [])]
        b = manifest.get("bounds")
        bounds = (tuple(map(float, b["min"])), tuple(map(float, b["max"]))) if b else None
        return cls(str(manifest.get("name", "scene")), sorted(floors, key=lambda f: f.elevation), rooms, bounds)

    @classmethod
    def load(cls, scenes_dir: Path, scene: str) -> House:
        path = scene_file(scenes_dir, scene, "scene.json")
        if path is None or not path.exists():
            return cls(name=scene)
        return cls.from_manifest(json.loads(path.read_text(encoding="utf-8")))

    def floor(self, floor_id: int | None) -> Floor | None:
        for f in self.floors:
            if f.id == floor_id:
                return f
        return None

    def floor_at(self, y: float) -> Floor | None:
        """The floor whose storey contains height y (the one just below it)."""
        best = None
        for f in self.floors:
            if y >= f.elevation - 0.6:
                best = f
        return best or (self.floors[0] if self.floors else None)

    def room_at(self, x: float, z: float, floor_id: int | None) -> Room | None:
        found = [r for r in self.rooms if r.floor == floor_id and r.contains(x, z)]
        return min(found, key=lambda r: r.area) if found else None

    def room_named(self, text: str | None) -> Room | None:
        key = _key(text)
        if not key:
            return None
        for r in self.rooms:
            if _key(r.name) == key:
                return r
        # "Living Room TV" or "living-room" (an ESPresense room id) both mean Living room.
        matches = [r for r in self.rooms if _key(r.name) and _key(r.name) in key]
        return max(matches, key=lambda r: len(_key(r.name))) if matches else None

    def inside(self, x: float, z: float, margin: float = 0.0) -> bool:
        if not self.bounds:
            return True
        (x0, _, z0), (x1, _, z1) = self.bounds
        return x0 - margin <= x <= x1 + margin and z0 - margin <= z <= z1 + margin

    def clamp(self, x: float, z: float, margin: float) -> tuple[float, float]:
        if not self.bounds:
            return x, z
        (x0, _, z0), (x1, _, z1) = self.bounds
        return min(max(x, x0 - margin), x1 + margin), min(max(z, z0 - margin), z1 + margin)

    def device_height(self, floor_id: int | None) -> float:
        f = self.floor(floor_id)
        return (f.elevation if f else 0.0) + 1.0


def _key(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def scene_file(scenes_dir: Path, name: str, file: str) -> Path | None:
    """A file inside scenes/<name>/web, or None if the request tries to leave that folder."""
    if not NAME.match(name):
        return None
    web = (scenes_dir / name / "web").resolve()
    try:
        target = (web / file).resolve()
    except (OSError, ValueError):
        return None
    if target != web and web not in target.parents:
        return None
    return target


def point_in_polygon(x: float, z: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, zi = poly[i]
        xj, zj = poly[j]
        if (zi > z) != (zj > z) and x < (xj - xi) * (z - zi) / ((zj - zi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def polygon_area(poly: list[tuple[float, float]]) -> float:
    a = 0.0
    for i in range(len(poly)):
        x0, z0 = poly[i]
        x1, z1 = poly[(i + 1) % len(poly)]
        a += x0 * z1 - x1 * z0
    return a / 2


def polygon_centroid(poly: list[tuple[float, float]]) -> tuple[float, float]:
    a = polygon_area(poly)
    if abs(a) < 1e-9:
        return (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly))
    cx = cz = 0.0
    for i in range(len(poly)):
        x0, z0 = poly[i]
        x1, z1 = poly[(i + 1) % len(poly)]
        cross = x0 * z1 - x1 * z0
        cx += (x0 + x1) * cross
        cz += (z0 + z1) * cross
    return cx / (6 * a), cz / (6 * a)


def room_radius(room: Room) -> float:
    return math.sqrt(max(room.area, 1.0) / math.pi)
