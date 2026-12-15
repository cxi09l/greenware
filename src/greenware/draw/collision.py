"""Collision shapes, fitted to each group's full-detail vertices as the bundle stores them (M0-19).

Each shape is in the asset's frame (metres, Z up) and holds every vertex of its group: its centre, axes and
corners are stored to the micrometre, and its sizes are then worked out against those stored values and
rounded up, so the stored shape still holds every stored vertex.
- box: the smallest box turned with the group's first part, so a box part gets its own box back.
- capsule: along that box's longest side, through its centre; the radius reaches the furthest vertex from
  that line and the length (between the two sphere centres) is the least that holds the rest.
- hull: the convex hull, as its corners, each one of the group's vertices. A hull of more than
  LIMITS["hull_points"] corners is reduced to that many (M1-42, greenware.draw.hull): it still holds every vertex,
  its corners are then new points outside the group, and the shape's `reduced` says how many corners the true hull
  had and the most the reduced one stands out from it, in millimetres. A growth over
  LIMITS["hull_growth"] of the group's longest side (LIMITS["hull_growth_m"] for a small group) is refused.
All of these are proposals, for review.
"""
from __future__ import annotations

import math

import numpy as np

from greenware.draw.kinds import axis_frame
from greenware.draw.mesh import place
from greenware.draw.nodes import nodes
from greenware.errors import GreenwareError
from greenware.record.limits import LIMITS
from greenware.record.schema import PartsRecord

UM = 1e-6
THINNEST = 0.001  # a proposal: a shape thinner than 1 mm is refused, as engines may fail to cook it


def _stored(v) -> list[float]:
    return [round(float(x), 6) + 0.0 for x in v]


def _up(x: float) -> float:
    """x rounded up to the micrometre (float noise just above a whole micrometre does not add one)."""
    return round(math.ceil(x / UM - 1e-6) * UM, 6) + 0.0


def group_points(record: PartsRecord, level0) -> dict[str, np.ndarray]:
    """Each group's level-0 vertices in the asset's frame, as the GLB stores them (32-bit floats)."""
    group_of = {p.id: p.group for p in record.parts}
    out: dict[str, list[np.ndarray]] = {}
    for prim in level0.primitives:
        pos = np.asarray(prim.mesh.positions, dtype=np.float32).astype(np.float64)
        part = np.asarray(prim.mesh.values["part"]).astype(int)
        for pid in np.unique(part):
            out.setdefault(group_of[int(pid)], []).append(pos[part == pid])
    return {g: np.concatenate(v) for g, v in out.items()}


def _refuse(group: str, why: str, fix: str) -> GreenwareError:
    return GreenwareError("BAD_GEOMETRY", f"collision: {group} {why}", fix)


def _box(group: str, pts: np.ndarray, turn: np.ndarray) -> dict:
    axes = np.asarray([_stored(a) for a in turn.T])  # rows: the first part's axes in the asset's frame
    local = pts @ axes.T
    center = np.asarray(_stored(axes.T @ ((local.min(axis=0) + local.max(axis=0)) / 2)))
    half = np.abs((pts - center) @ axes.T).max(axis=0)
    size = [2 * _up(h) for h in half]
    if min(size) < THINNEST:
        raise _refuse(group, f"is {min(size) * 1000:g} mm thin across its first part, under the 1 mm a collision "
                             f"shape needs", "fit it with a capsule, or give the group some depth")
    return {"group": group, "shape": "box", "center": center.tolist(), "axes": axes.tolist(),
            "size": [round(s, 6) + 0.0 for s in size]}


def _capsule(group: str, pts: np.ndarray, turn: np.ndarray) -> dict:
    axes = np.asarray([_stored(a) for a in turn.T])
    local = pts @ axes.T
    axis = axes[int(np.argmax(local.max(axis=0) - local.min(axis=0)))]
    center = np.asarray(_stored(axes.T @ ((local.min(axis=0) + local.max(axis=0)) / 2)))
    t = (pts - center) @ axis
    off = np.linalg.norm(pts - center - np.outer(t, axis), axis=1)
    radius = _up(float(off.max()))
    if 2 * radius < THINNEST:
        raise _refuse(group, f"is {2 * radius * 1000:g} mm across its longest side's line, under the 1 mm a "
                             f"collision shape needs", "fit it with a box, or give the group some width")
    reach = np.sqrt(np.maximum(radius * radius - off * off, 0.0))
    half = _up(max(float((np.abs(t) - reach).max()), 0.0))
    return {"group": group, "shape": "capsule", "center": center.tolist(), "axis": axis.tolist(),
            "radius": radius, "length": round(2 * half, 6) + 0.0}


def _hull(group: str, pts: np.ndarray, turn: np.ndarray) -> dict:
    import manifold3d

    longest = max(_box(group, pts, turn)["size"])  # refuses a group thinner than 1 mm across its first part
    unique = np.unique(np.round(pts, 6), axis=0)
    hull = manifold3d.Manifold.hull_points(unique)
    if hull.is_empty() or hull.volume() <= 0:
        raise _refuse(group, "is flat, so its convex hull holds nothing", "fit it with a box or a capsule")
    # The hull's corners are some of the points it was given, so each is found by its stored value.
    corners = np.asarray(hull.to_mesh64().vert_properties, dtype=np.float64)[:, :3]
    given = {tuple(_stored(u)) for u in unique}
    points = sorted({tuple(_stored(c)) for c in corners})
    if not set(points) <= given:
        raise GreenwareError("BAD_GEOMETRY", f"collision: {group}'s hull has a corner that is none of its vertices",
                             "report this as a bug")
    if len(points) > LIMITS["hull_points"]:
        return _reduced(group, pts, longest)
    return {"group": group, "shape": "hull", "points": [list(p) for p in points]}


def _reduced(group: str, pts: np.ndarray, longest: float) -> dict:
    """The hull of these points, reduced to the engines' limit, with how far it grew; or a refusal."""
    from greenware.draw.hull import reduce_hull

    found = reduce_hull(pts, LIMITS["hull_points"])
    if found is None:
        raise GreenwareError("BAD_GEOMETRY", f"collision: {group}'s hull could not be reduced around its vertices",
                             "report this as a bug")
    points, corners, growth = found
    growth_mm = round(_up(growth) * 1000, 3)
    allowed_mm = round(max(LIMITS["hull_growth_m"], LIMITS["hull_growth"] * longest) * 1000, 3)
    if growth_mm > allowed_mm:
        raise _refuse(group, f"has a convex hull of {corners} corners, more than {LIMITS['hull_points']} "
                             f"(Unity's convex colliders hold at most 255 triangles), and reduced to "
                             f"{LIMITS['hull_points']} it would stand out {growth_mm:g} mm, over the {allowed_mm:g} mm "
                             f"allowed ({LIMITS['hull_growth'] * 1000:g} mm for each metre of its longest side, and "
                             f"never under {LIMITS['hull_growth_m'] * 1000:g} mm)",
                      "fit it with shape='box' or shape='capsule', or split it into smaller groups and give "
                      "each its own collision(groups=[...], shape=...); place a named box or capsule with collider()")
    return {"group": group, "shape": "hull", "points": [list(p) for p in points],
            "reduced": {"corners": corners, "growth_mm": growth_mm}}


def fit(record: PartsRecord, level0, worlds: list[np.ndarray]) -> list[dict]:
    """The sidecar's collision shapes, in the order the program named them."""
    if not record.collision:
        return []
    points = group_points(record, level0)
    bones = record.bone_of_parts() if record.bones else []
    rigid = {g: b for g, (rule, b) in record.skin_rules().items() if rule == "rigid"} if record.skin else {}
    first = {}
    for p in record.parts:
        first.setdefault(p.group, p.id)
    out = []
    for c in record.collision:
        for group in c.groups:
            turn = np.asarray(worlds[first[group]], dtype=np.float64)[:3, :3]
            if c.shape == "box":
                out.append(_box(group, points[group], turn))
            elif c.shape == "capsule":
                out.append(_capsule(group, points[group], turn))
            else:
                out.append(_hull(group, points[group], turn))
            if bones:  # a group weighted rigid on a bone (M2-01) moves with that bone, and so does its shape
                out[-1]["bone"] = rigid.get(group, bones[first[group]])
    return out


def authored_shapes(record: PartsRecord, worlds: list[np.ndarray]) -> list[dict]:
    if not record.colliders:
        return []
    bones = record.bone_of_parts() if record.bones else []
    _, rides = nodes(record, worlds)
    out = []
    for collider in record.colliders or []:
        shape = collider.shape
        frame = place(collider.at, collider.turn) @ place(shape.at, shape.turn)
        if collider.on is not None:
            frame = worlds[collider.on] @ frame
        entry = {"group": collider.name, "name": collider.name, "shape": shape.kind}
        if shape.kind == "box":
            entry.update(center=_stored(frame[:3, 3]), axes=[_stored(a) for a in frame[:3, :3].T],
                         size=_stored(shape.params["size"]))
        else:
            direction = frame[:3, :3] @ axis_frame(shape.params["axis"])[:, 2]
            length, radius = shape.params["length"], shape.params["radius"]
            entry.update(center=_stored(frame[:3, 3] + direction * length / 2), axis=_stored(direction),
                         radius=_stored([radius])[0], length=_stored([max(0, length - 2 * radius)])[0])
        if bones:
            entry["bone"] = bones[collider.on] if collider.on is not None else record.bones[0].name
        if collider.on is not None and rides[collider.on] is not None:
            entry["node"] = rides[collider.on]
        out.append(entry)
    return out


def gameplay_table(record: PartsRecord, level0, worlds: list[np.ndarray]) -> dict:
    """The sidecar's gameplay: only what the program said ({} when it said nothing)."""
    out: dict = {}
    shapes = fit(record, level0, worlds) + authored_shapes(record, worlds)
    if shapes:
        out["collision"] = shapes
    g = record.gameplay
    if g is not None:
        if g.surface:
            out["surface"] = dict(g.surface)
        if g.mass_kg is not None:
            out["mass_kg"] = float(g.mass_kg)
        if g.project is not None:
            out["project"] = g.project
        if g.damage:
            out["damage"] = [
                {"name": s.name, "node": s.node, "groups": list(s.groups),
                 "parts": [p.id for p in record.parts if p.group in s.groups],
                 "triangles": sum(p.mesh.triangles for p in level0.primitives if p.node == s.node)}
                for s in g.damage]
    return out


def _box_touches(faces: np.ndarray, shape: dict) -> bool:
    """Triangle/box separating axes, in the box frame. Contact at a face or an edge counts."""
    half = np.asarray(shape["size"]) / 2 + UM
    local = (faces - shape["center"]) @ np.asarray(shape["axes"]).T
    local = local[np.all((local.min(axis=1) <= half) & (local.max(axis=1) >= -half), axis=1)]
    edges = np.roll(local, -1, axis=1) - local
    cross = np.cross(edges[:, :, None], np.eye(3)).reshape(len(local), 9, 3)
    normals = np.cross(edges[:, 0], edges[:, 1])[:, None]
    axes = np.concatenate([cross, normals], axis=1)
    projected = local @ axes.transpose(0, 2, 1)
    span = np.abs(axes) @ half
    return bool(np.any(np.all((projected.min(axis=1) <= span) & (projected.max(axis=1) >= -span), axis=1)))


def _capsule_touches(faces: np.ndarray, shape: dict) -> bool:
    from greenware.measure.surface import point_faces, segment_faces

    center = np.asarray(shape["center"])
    half = np.asarray(shape["axis"]) * (shape["length"] / 2)
    start, end = center - half, center + half
    square = (shape["radius"] + UM) ** 2
    vertices = faces.reshape(-1, 3) - start
    length_sq = np.dot(2 * half, 2 * half)
    nearest = (np.clip(vertices @ (2 * half) / length_sq, 0, 1)[:, None] * (2 * half)
               if length_sq else 0)
    return bool(np.any(point_faces(start, faces) <= square)
                or np.any(point_faces(end, faces) <= square)
                or np.any(np.sum((vertices - nearest) ** 2, axis=1) <= square)
                or np.any(segment_faces(start, end, faces) <= square))


def collider_warnings(gameplay: dict, surfaces: dict) -> list[str]:
    """Warn about hulls reduced to the engines' limit, and about authored shapes beyond the drawn bounds or isolated
    from the drawn geometry at rest."""
    reduced = [f"collision: {s['group']}'s hull is reduced from {s['reduced']['corners']} corners to "
               f"{len(s['points'])}, and stands out at most {s['reduced']['growth_mm']:g} mm from the group's own hull"
               for s in gameplay.get("collision", []) if "reduced" in s]
    return reduced + _authored_warnings(gameplay, surfaces)


def _authored_warnings(gameplay: dict, surfaces: dict) -> list[str]:
    authored = [shape for shape in gameplay.get("collision", []) if "name" in shape]
    if not authored:
        return []
    faces = np.concatenate([surface.faces for surface in surfaces.values()])
    lo, hi = faces.min(axis=(0, 1)), faces.max(axis=(0, 1))
    face_lo, face_hi = faces.min(axis=1), faces.max(axis=1)
    warned = []
    for shape in authored:
        name, center = shape["name"], np.asarray(shape["center"])
        box = shape["shape"] == "box"
        if box:
            reach = np.abs(np.asarray(shape["axes"])).T @ (np.asarray(shape["size"]) / 2)
        else:
            reach = np.abs(shape["axis"]) * shape["length"] / 2 + shape["radius"]
        low, high = center - reach, center + reach
        if np.any(low < lo - UM) or np.any(high > hi + UM):
            warned.append(f"collider {name} extends outside the asset's bounds; check its at=, turn= and size")
        relevant = faces[np.all((face_lo <= high + UM) & (face_hi >= low - UM), axis=1)]
        touches = _box_touches(relevant, shape) if box else _capsule_touches(relevant, shape)
        if not touches and not _inside_drawn_solid(center, hi, surfaces):
            warned.append(f"collider {name} touches no drawn part; check its at=, turn= and on=")
    return warned


def _inside_drawn_solid(center: np.ndarray, high: np.ndarray, surfaces: dict) -> bool:
    """No surface intersection can also mean that the collider is wholly inside a closed part."""
    end = center + np.array([1.0, 0.1234567, 0.2345678]) * (abs(high[0] - center[0]) + 1.0)
    for surface in surfaces.values():
        vertices = surface.topology[0]
        if np.all(center >= vertices.min(axis=0)) and np.all(center <= vertices.max(axis=0)):
            if surface.solid is not None and len(surface.solid.ray_cast(tuple(center), tuple(end))) % 2:
                return True
    return False
