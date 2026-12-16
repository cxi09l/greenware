"""Localize faults on an existing failed mesh without changing its vertices."""
from __future__ import annotations

import numpy as np


def point(v):
    return "(" + ", ".join(f"{x:.6g}" for x in v) + ") m"


def edge_fault(indices):
    """Find one non-manifold or equally directed edge after welding seam duplicates.

    Neighboring triangles share an edge in opposite directions. When the two agree,
    topology alone cannot say which triangle should change.
    """
    if not len(indices) or len(indices) > 100_000:
        return None
    edges = np.column_stack((indices.ravel(), indices[:, [1, 2, 0]].ravel()))
    ends = np.sort(edges, axis=1)
    order = np.lexsort((ends[:, 1], ends[:, 0]))
    sorted_ends = ends[order]
    start = np.r_[0, np.flatnonzero(np.any(sorted_ends[1:] != sorted_ends[:-1], axis=1)) + 1]
    count = np.diff(np.r_[start, len(order)])
    pairs = start[count == 2]
    # Prefer a concrete winding conflict over an open boundary.
    conflicts = pairs[np.all(edges[order[pairs]] == edges[order[pairs + 1]], axis=1)]
    if len(conflicts):
        i, reason, n = int(conflicts[0]), "same direction", 2
    else:
        bad = np.flatnonzero(count != 2)
        if not len(bad):
            return None
        i, n = int(start[bad[0]]), int(count[bad[0]])
        reason = "boundary" if n == 1 else f"{n} faces"
    return reason, [int(e // 3) for e in order[i:i + min(n, 4)]], tuple(map(int, sorted_ends[i]))


def location(mesh, frm, to):
    """Describe drawn rows. Source indices can differ after shape operations."""
    if len(mesh.indices) > 100_000:
        return " (edge localization limited to 100,000 triangles)"
    remap = np.arange(len(mesh.positions))
    remap[frm] = to
    match = edge_fault(remap[mesh.indices])
    if not match:
        return " (no single conflicting edge identified)"
    reason, rows, (a, b) = match
    label = "triangle" if len(rows) == 1 else "triangles"
    return (f". Inspect drawn {label} {', '.join(map(str, rows))} at edge "
            f"{point(mesh.positions[a])} to {point(mesh.positions[b])} ({reason}, operand frame)")
