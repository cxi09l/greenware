"""Compare the placed renderer's indexed draws to Greenware's full-detail glTF primitives."""
from __future__ import annotations

import math
from collections import Counter
from uuid import UUID

# Use the same non-default values both times, including a material already used in game.minimal.
PLACEMENT = {"position": [23, -17, 42], "angles": [5, 37, 9], "scale": [1.25, 1.25, 1.25]}
OVERRIDE = "materials/default.vmat"
POSITION_EPS = 0.002  # inches


def _source_faces(bundle, materials):
    """Rotate the verified glTF directly, without going through the exporter's OBJ."""
    for primitive, points, normals in bundle.at_rest():
        vertices = [
            (float(z) / .0254, float(x) / .0254, float(y) / .0254,
             float(nz), float(nx), float(ny), float(u), float(v))
            for (x, y, z), (nx, ny, nz), (u, v) in zip(points, normals, primitive.uv0, strict=True)
        ]
        for face in primitive.indices:
            yield materials[primitive.material], tuple(vertices[i] for i in face)


def _area(a, b, c):
    u, v, w = (b[i] - a[i] for i in range(3))
    x, y, z = (c[i] - a[i] for i in range(3))
    return math.hypot(v * z - w * y, w * x - u * z, u * y - v * x) / 2


def _match(actual, candidates, label):
    # The compiler may repack vertices and reorder faces. A cyclic permutation keeps the winding.
    problem = "material or position"
    for number, expected in enumerate(candidates):
        for shift in range(3):
            corners = actual[shift:] + actual[:shift]
            if math.dist(corners[0][:3], expected[0][:3]) > POSITION_EPS:
                continue
            if any(math.dist(a[:3], b[:3]) > POSITION_EPS for a, b in zip(corners, expected)):
                if all(math.dist(corners[-i][:3], expected[i][:3]) <= POSITION_EPS for i in (1, 2)):
                    problem = "winding"
                continue
            if any(math.dist(a[3:6], b[3:6]) > .035 for a, b in zip(corners, expected)):
                problem = "normal"
                continue
            uv_error = max(math.dist(a[6:], b[6:]) for a, b in zip(corners, expected))
            if uv_error > .002:
                problem = "UV"
                continue
            candidates.pop(number)
            return uv_error
    raise ValueError(f"{label} differs in {problem}. First native corner {actual[0]}")


def measure(bundle, plan, native):
    if bundle.sidecar.get("gameplay", {}).get("damage"):
        raise ValueError("A static readback cannot verify mutually exclusive damage states")
    if plan["bundle_generation"] != bundle.generation or plan["model"] != native["model"]:
        raise ValueError("The staged generation or the placed model path differs")
    if not UUID(native["id"]).int or native["material_override"] != OVERRIDE:
        raise ValueError("Missing placed object or project material override")
    for key, target in PLACEMENT.items():
        if not math.dist(native[key], target) <= .001:
            raise ValueError(f"Placed {key} differs from {target}")

    remaining, source_area = {}, 0.0
    for material, tri in _source_faces(bundle, plan["materials"]):
        remaining.setdefault(material, []).append(tri)
        source_area += _area(*tri)
    vertices = native["vertices"]
    if any(len(v) != 8 or not all(map(math.isfinite, v)) for v in vertices):
        raise ValueError("Invalid position, normal or UV in the native vertices")
    counts, used = Counter(), set()
    area = max_uv_error = 0.0
    for draw in native["draws"]:
        material, indices = draw["material"], draw["indices"]
        if not indices or len(indices) % 3 or any(not 0 <= i < len(vertices) for i in indices):
            raise ValueError(f"Invalid native triangle indices for {material}")
        used.update(indices)
        for at in range(0, len(indices), 3):
            corners = [vertices[i] for i in indices[at:at + 3]]
            error = _match(corners, remaining.get(material, []), f"{material} triangle {at // 3}")
            max_uv_error = max(max_uv_error, error)
            area += _area(*corners)
            counts[material] += 1
    if not used or any(remaining.values()) or counts.total() * 3 != native["index_count"]:
        raise ValueError("The full-detail triangle count or draw coverage differs")
    if not math.isclose(area, source_area, rel_tol=.0005, abs_tol=.0001):
        raise ValueError(f"The native area {area} differs from the source area {source_area}")
    return {
        "bundle_generation": bundle.generation,
        **{k: native[k] for k in ("id", "model", "material_override", *PLACEMENT)},
        "triangles": counts.total(), "triangles_by_material": dict(counts),
        "area_inches2": area, "source_area_inches2": source_area, "max_uv_error": max_uv_error,
        "min_inches": [min(vertices[i][axis] for i in used) for axis in range(3)],
        "max_inches": [max(vertices[i][axis] for i in used) for axis in range(3)],
    }


def check_placement(first, revised):
    if first["pid"] == revised["pid"]:
        raise ValueError("Reopen the saved scene in a fresh editor")
    for key in ("id", "model", "material_override"):
        if first[key] != revised[key]:
            raise ValueError(f"The revision changed the placed object's {key}")
    for key in PLACEMENT:
        if not math.dist(first[key], revised[key]) <= .001:
            raise ValueError(f"The revision changed the placed object's {key}")


def check_revision(first, revised):
    check_placement(first, revised)
    if first["bundle_generation"] == revised["bundle_generation"]:
        raise ValueError("The revision requires another bundle generation")
    if all(math.dist(first[k], revised[k]) <= POSITION_EPS for k in ("min_inches", "max_inches")):
        raise ValueError("Change a measured dimension for the revision test")
