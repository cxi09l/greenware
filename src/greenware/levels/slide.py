"""Per-vertex motion between two actual, already drawn far levels.

Interpolate each edge of a ribbon along its length. For other surviving parts take
the closest point on their own next surface. No vertex can jump to an unrelated
part of the same material. A disappearance must leave no visible triangles.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from greenware.bundle.values import SLIDE


@dataclass
class Piece:
    points: np.ndarray
    uv: np.ndarray
    faces: np.ndarray
    delta: np.ndarray


def _pieces(level):
    """Split the material batches at their original part boundaries, once per level."""
    parts = {}
    for prim in level.primitives:
        mesh = prim.mesh
        delta = np.zeros_like(mesh.positions, dtype=np.float64)
        mesh.values.update(zip(SLIDE, delta.T))
        ids = mesh.values["part"].astype(np.int64)
        # _concat appends complete parts in record order. Each part owns its vertices.
        starts = np.r_[0, np.flatnonzero(np.diff(ids)) + 1, len(ids)]
        edges = np.searchsorted(ids[mesh.indices[:, 0]], ids[starts[:-1]])
        for lo, hi, f, g in zip(starts, starts[1:], edges, np.r_[edges[1:], len(mesh.indices)]):
            pid = int(ids[lo])
            uv = level.ribbon_uv.get(pid, mesh.uv0[lo:hi])
            parts[pid] = Piece(mesh.positions[lo:hi], uv, mesh.indices[f:g] - lo, delta[lo:hi])
    return parts


def _blade(near, far):
    # uv0 has u across the blade and v from base to tip. A pointed end
    # (one vertex at u=.5) belongs to both edges.
    blade = far if far is not None else near
    u, v = blade.uv.T
    order = np.lexsort((u, v))
    steps, first = np.unique(v[order], return_index=True)
    last = np.r_[first[1:] - 1, len(order) - 1]
    sides = []
    for picks in (first, last):
        line = blade.points[order[picks]]
        sides.append(np.column_stack([np.interp(near.uv[:, 1], steps, col) for col in line.T]))
    t = near.uv[:, :1] if far is not None else 0.5
    return sides[0] * (1 - t) + sides[1] * t


def _target(near, far, *, proxy=False):
    from greenware.measure.inside import Near

    if far is None or len(far.faces) == 0:
        return (near.points.min(axis=0) + near.points.max(axis=0)) * 0.5
    if np.array_equal(near.points, far.points) and np.array_equal(near.faces, far.faces):
        return near.points
    # A block can have the same triangle indices as each constituent box, even
    # when it is twice as large or faces the opposite way.
    if not proxy and near.points.shape == far.points.shape and np.array_equal(near.faces, far.faces):
        return far.points
    triangles = far.points[far.faces]
    at, weights = Near(triangles)(near.points)
    return (triangles[at] * weights[..., None]).sum(axis=1)


def prepare(record, levels):
    """Fill three scalar lanes in author axes, relative to each mesh's moving node."""
    from greenware.levels.rules import block_leads

    if not levels or not any(b.name == "level_slide" for b in record.behaviours or ()):
        return
    current = _pieces(levels[0])
    # The GLBs share the near level's joint frames. Mirror _in_node in bundle.write.
    rotations = {n.name: n.world[:3, :3] for n in levels[0].nodes}
    # Each interchangeable rigid mesh sits at the asset origin, with no joint rotation.
    rotations.update({state.node: np.eye(3) for state in record.damage_states()})
    for level, following in zip(levels, levels[1:]):
        target = _pieces(following)
        if following.card is not None:
            # The final cutout has no matching blade tips. Hold both levels at their rest positions.
            break
        blocks = block_leads(record, following.index)
        for pid, near in current.items():
            p = record.parts[pid]
            far = target.get(blocks.get(p.group, pid))
            if p.shape.kind == "ribbon" and p.group not in blocks:
                end = _blade(near, far)
            else:
                end = _target(near, far, proxy=p.group in blocks)
            near.delta[:] = end - near.points
        # A renderer applies the displacement before its parent transforms.
        for prim in level.primitives:
            values = prim.mesh.values
            delta = np.column_stack([values[name] for name in SLIDE])
            if prim.node is not None:
                delta = delta @ rotations[prim.node]
            delta[np.abs(delta) < 1e-14] = 0.0
            values.update(zip(SLIDE, delta.T))
        current = target
    # _pieces initialized the last level to zero.
