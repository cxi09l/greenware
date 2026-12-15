"""Outward winding for closed indexed surfaces with separately authored render seams."""
from __future__ import annotations

import numpy as np

from greenware.errors import Fault


def orient_outward(positions: np.ndarray, indices: np.ndarray) -> np.ndarray:
    """Return outward face rows, using welded positions only to reason about connectivity."""
    points, ids = np.unique(positions, axis=0, return_inverse=True)
    faces = ids.ravel()[indices]
    _, first, copies = np.unique(np.sort(faces, axis=1), axis=0, return_index=True, return_inverse=True)
    repeated = np.flatnonzero(first[copies.ravel()] != np.arange(len(faces)))
    if len(repeated):
        row = int(repeated[0])
        other = int(first[copies.ravel()[row]])
        raise Fault(f"mesh triangles {other} and {row} use the same three positions",
                    f"delete triangle row {row} from indices, then build again")

    peer, reversed_pair = _edge_neighbours(faces)
    flip, shells = _coherent_shells(peer.reshape(-1, 3) // 3, reversed_pair.reshape(-1, 3))
    _check_vertex_fans(faces, peer, flip, len(points))
    for shell in shells:
        tri = points[faces[shell]]
        tri -= tri[0, 0].copy()  # signed volume around a point on this shell, not the asset origin
        six_volumes = np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2]))
        six_volumes[flip[shell]] *= -1
        total = six_volumes.sum()
        if abs(total) <= 16 * np.finfo(float).eps * np.abs(six_volumes).sum():
            raise Fault(f"the closed mesh piece containing triangle {shell[0]} has no clear enclosed volume",
                        "give the piece a solid interior with non-overlapping faces, then build again")
        if total < 0:
            flip[shell] = ~flip[shell]
    if not flip.any():
        return indices
    result = indices.copy()
    result[flip] = result[flip][:, [0, 2, 1]]
    return result


def _edge_neighbours(faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Match each directed triangle edge with the other edge along the same welded segment."""
    start, end = faces.ravel(), faces[:, [1, 2, 0]].ravel()
    lo, hi = np.minimum(start, end), np.maximum(start, end)
    order = np.lexsort((hi, lo))
    lower, upper = lo[order], hi[order]
    cuts = np.r_[0, np.flatnonzero((lower[1:] != lower[:-1]) | (upper[1:] != upper[:-1])) + 1, len(order)]
    counts = np.diff(cuts)
    crowded = np.flatnonzero(counts > 2)
    if len(crowded):
        i = int(crowded[0])
        row = int(order[cuts[i]]) // 3
        raise Fault(f"a nonmanifold edge at mesh triangle {row} belongs to {counts[i]} triangles",
                    "leave exactly two faces on each edge, or put separately closed pieces in their own mesh calls")
    boundary = np.flatnonzero(counts == 1)
    if len(boundary):
        row = int(order[cuts[boundary[0]]]) // 3
        raise Fault(f"the mesh is open: triangle {row} has a boundary edge",
                    "close the opening along that edge, or omit orient if you mean to draw an open mesh")
    twin = np.empty_like(order)
    twin[order] = order.reshape(-1, 2)[:, ::-1].ravel()
    return twin, (start < end) == (start[twin] < end[twin])


def _coherent_shells(peers: np.ndarray, reversed_pair: np.ndarray) -> tuple[np.ndarray, list[np.ndarray]]:
    """Propagate winding across the closed edge graph. Return flips and the connected sets of rows."""
    votes = np.full(len(peers), -1, dtype=np.int8)
    shells = []
    for start in range(len(peers)):
        if votes[start] >= 0:
            continue
        pending, shell = [start], []
        votes[start] = 0
        while pending:
            row = pending.pop()
            shell.append(row)
            for other, flip in zip(peers[row], reversed_pair[row]):
                want = int(votes[row]) ^ int(flip)
                if votes[other] == -1:
                    votes[other] = want
                    pending.append(int(other))
                elif votes[other] != want:
                    raise Fault(f"mesh triangles {row} and {other} have conflicting winding around this closed piece",
                                "give that piece a consistently orientable surface, or separate it into closed solids")
        shells.append(np.asarray(shell))
    return votes.astype(bool), shells


def _check_vertex_fans(faces: np.ndarray, peer: np.ndarray, flip: np.ndarray, vertices: int) -> None:
    """Every closed, orientable vertex must have one connected loop of incident faces."""
    rows = np.arange(len(faces))[:, None] * 3
    corners = np.arange(3)
    outgoing = rows + (corners + 2 * flip[:, None]) % 3
    across = peer[outgoing.ravel()]
    positions = faces.ravel()
    across_end = across - across % 3 + (across + 1) % 3
    follows = np.where(positions[across] == positions, across, across_end)
    seen = np.zeros(len(positions), dtype=bool)
    fan = np.zeros(vertices, dtype=bool)
    for start, vertex in enumerate(positions):
        if seen[start]:
            continue
        if fan[vertex]:
            raise Fault(f"mesh triangle {start // 3} meets separate face fans at one vertex",
                        "join the neighbouring faces into one closed fan, or place the touching shells in separate meshes")
        fan[vertex] = True
        corner = start
        while not seen[corner]:
            seen[corner] = True
            corner = follows[corner]