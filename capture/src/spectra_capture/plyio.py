"""Minimal binary PLY reader/writer for point-like data (Gaussian splats, point clouds).

Meshes (with list properties) are loaded through trimesh instead.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

_PLY_TO_NP = {
    "char": "i1", "int8": "i1",
    "uchar": "u1", "uint8": "u1",
    "short": "i2", "int16": "i2",
    "ushort": "u2", "uint16": "u2",
    "int": "i4", "int32": "i4",
    "uint": "u4", "uint32": "u4",
    "float": "f4", "float32": "f4",
    "double": "f8", "float64": "f8",
}
_NP_TO_PLY = {"i1": "char", "u1": "uchar", "i2": "short", "u2": "ushort",
              "i4": "int", "u4": "uint", "f4": "float", "f8": "double"}


def _read_header(f) -> tuple[str, list[tuple[str, int, list[tuple[str, str]]]]]:
    if f.readline().strip() != b"ply":
        raise ValueError("not a PLY file")
    fmt = None
    elements: list[tuple[str, int, list[tuple[str, str]]]] = []
    while True:
        line = f.readline()
        if not line:
            raise ValueError("unexpected end of file inside PLY header")
        tok = line.decode("ascii", "replace").split()
        if not tok:
            continue
        if tok[0] == "format":
            fmt = tok[1]
        elif tok[0] == "element":
            elements.append((tok[1], int(tok[2]), []))
        elif tok[0] == "property":
            if not elements:
                raise ValueError("PLY property before any element")
            if tok[1] == "list":
                raise ValueError(
                    f"PLY element '{elements[-1][0]}' has a list property ({tok[-1]}); "
                    "this reader handles point data only - load meshes with trimesh")
            elements[-1][2].append((tok[2], _PLY_TO_NP[tok[1]]))
        elif tok[0] == "end_header":
            break
    if fmt is None:
        raise ValueError("PLY header has no format line")
    return fmt, elements


def read_ply(path: str | Path) -> dict[str, np.ndarray]:
    """Read every element of a binary PLY into a numpy structured array."""
    with open(path, "rb") as f:
        fmt, elements = _read_header(f)
        if fmt == "binary_little_endian":
            endian = "<"
        elif fmt == "binary_big_endian":
            endian = ">"
        else:
            raise ValueError(f"unsupported PLY format '{fmt}' (only binary is supported)")
        out: dict[str, np.ndarray] = {}
        for name, count, props in elements:
            dtype = np.dtype([(p, endian + t) for p, t in props])
            data = np.fromfile(f, dtype=dtype, count=count)
            if len(data) != count:
                raise ValueError(f"PLY element '{name}' is truncated ({len(data)}/{count})")
            out[name] = data
    return out


def ply_element_count(path: str | Path, element: str = "vertex") -> int:
    """Read only the header and return the number of items in an element."""
    with open(path, "rb") as f:
        _, elements = _read_header(f)
    for name, count, _ in elements:
        if name == element:
            return count
    raise KeyError(element)


def structured(columns: dict[str, np.ndarray]) -> np.ndarray:
    """Build a structured array from equally long 1-D columns (order is preserved)."""
    n = len(next(iter(columns.values())))
    dtype = np.dtype([(k, np.asarray(v).dtype.str.replace(">", "<").replace("=", "<")) for k, v in columns.items()])
    arr = np.empty(n, dtype=dtype)
    for k, v in columns.items():
        arr[k] = v
    return arr


def write_ply(path: str | Path, elements: dict[str, np.ndarray], comments: list[str] | None = None) -> None:
    """Write structured arrays as a binary little-endian PLY."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["ply", "format binary_little_endian 1.0"]
    for c in comments or []:
        lines.append(f"comment {c}")
    prepared = {}
    for name, arr in elements.items():
        lines.append(f"element {name} {len(arr)}")
        fields = []
        for field in arr.dtype.names:
            code = arr.dtype[field].str[1:]
            if code not in _NP_TO_PLY:
                raise ValueError(f"unsupported dtype {arr.dtype[field]} for PLY property {field}")
            lines.append(f"property {_NP_TO_PLY[code]} {field}")
            fields.append((field, "<" + code))
        prepared[name] = arr.astype(np.dtype(fields), copy=False)
    lines.append("end_header")
    with open(path, "wb") as f:
        f.write(("\n".join(lines) + "\n").encode("ascii"))
        for arr in prepared.values():
            arr.tofile(f)


def write_point_cloud(path: str | Path, points: np.ndarray, colors: np.ndarray | None = None) -> None:
    """Write xyz (+ optional uint8 rgb) points, readable by CloudCompare / MeshLab / Blender."""
    pts = np.asarray(points, dtype=np.float32)
    cols = {"x": pts[:, 0], "y": pts[:, 1], "z": pts[:, 2]}
    if colors is not None:
        c = np.asarray(colors)
        if c.dtype != np.uint8:
            c = np.clip(np.round(c * 255.0), 0, 255).astype(np.uint8)
        cols.update({"red": c[:, 0], "green": c[:, 1], "blue": c[:, 2]})
    write_ply(path, {"vertex": structured(cols)})
