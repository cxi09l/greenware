"""Guarded far-level box replacement using the occupied volume of the source solids."""
from __future__ import annotations

import numpy as np

from greenware.draw.kinds import draw_box, draw_shape
from greenware.draw.mesh import Mesh, place
from greenware.errors import GreenwareError
from greenware.levels.rules import present, rule

MIN_BLOCK_FILL = 0.85


def block_mesh(record, lead: int, worlds: list[np.ndarray], binary) -> tuple[Mesh, float]:
    """Draw a proxy in its lead part's frame after checking the source geometry at level 0."""
    import manifold3d as m3

    from greenware.draw.solids import to_manifold

    first = record.parts[lead]
    group = first.group
    level = rule(record, group).block
    members = [part for part in record.parts if part.group == group]
    ids = {part.id for part in members}

    def refused(reason: str, first_try: str = "") -> GreenwareError:
        return GreenwareError("BAD_GEOMETRY", f"block for {group!r} {reason}",
                              first_try + f"give {group} drop(from_level={level}) and give an authored stand-in group "
                              f"show_from({level}) instead")

    near = present(record, 0)
    material = (record.materials or {}).get(first.material)
    if any(part.material != first.material for part in members):
        raise refused("needs one material, but the source parts use different materials")
    if material is not None and (material.base_map or material.mr_map or material.normal_map
                                 or material.occlusion_map or material.alpha_mode in ("BLEND", "MASK")):
        raise refused("needs an opaque material without texture maps")
    if any((part.values or {}) != (first.values or {}) for part in members):
        raise refused("cannot keep different per-part values on one box")

    def functions(part):  # the box takes its lead's functions, called on the box's own vertices (M2-06)
        given = part.per_vertex
        return None if given is None else (given.values, given.colors)

    if any(functions(part) != functions(first) for part in members):
        raise refused("cannot keep colours or values from different functions on one box",
                      f"give every part of {group} the same function for each value and for its colours; or ")
    if any(behaviour.name == "wind" for behaviour in (record.behaviours or [])):
        raise refused("cannot keep the source group's wind deformation")
    for part in members:
        if not near[part.id]:
            raise refused("needs all its source pieces present at level 0")
        ancestor = part
        while True:
            if ancestor.moves is not None or ancestor.bone is not None or ancestor.along is not None:
                raise refused("cannot freeze moving, skinned or path-placed source parts in a box")
            if ancestor.id not in ids and rule(record, ancestor.group) != "keep":
                raise refused("cannot replace parts whose parent changes across far levels")
            if ancestor.on is None:
                break
            ancestor = record.parts[ancestor.on]
    attached = []
    for part in record.parts:
        child = part.on is not None and attached[part.on]
        if child and part.id not in ids:
            raise refused(f"cannot keep child group {part.group!r} attached to the disappearing parts")
        attached.append(child or part.id in ids)

    # Reorient the fitted box with its first member, including any transform on that shape.
    local_frame = place(first.shape.at, first.shape.turn)
    frame = worlds[lead] @ local_frame
    inv = np.eye(4)
    inv[:3, :3] = frame[:3, :3].T
    inv[:3, 3] = -(inv[:3, :3] @ frame[:3, 3])
    lower, upper = np.full(3, np.inf), np.full(3, -np.inf)
    solids = []
    for part in members:
        try:
            mesh = draw_shape(part.shape.model_dump(), 0, binary=binary).transformed(inv @ worlds[part.id])
        except ValueError as error:
            raise refused(f"cannot draw full-detail part {part.id}: {error}") from None
        if mesh.colors is not None or mesh.values:
            raise refused(f"cannot keep the per-vertex colours or values of part {part.id} on one box")
        try:
            solid = to_manifold(mesh)
        except ValueError as error:
            raise refused(f"needs closed, outward solids; part {part.id}: {error}") from None
        lower = np.minimum(lower, mesh.positions.min(axis=0))
        upper = np.maximum(upper, mesh.positions.max(axis=0))
        solids.append(solid)
    size = upper - lower
    if np.any(size <= 0):
        raise refused("needs a box with nonzero depth in each direction")
    occupied = m3.Manifold.batch_boolean(solids, m3.OpType.Add)
    if occupied.status() != m3.Error.NoError:
        raise refused("could not measure the occupied union of the source parts")
    fill = occupied.volume() / np.prod(size)
    # The boolean reads float32 geometry. Keep the exact threshold usable to its numerical precision.
    if fill < MIN_BLOCK_FILL - 1e-7:
        raise refused(f"fills {fill:.1%} of its box and needs at least {MIN_BLOCK_FILL:.0%}")
    local_frame[:3, 3] += local_frame[:3, :3] @ ((lower + upper) / 2)
    return draw_box({"size": size}).transformed(local_frame), float(size.min())
