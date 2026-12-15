"""Normals and texture coordinates for free-form mesh parts."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from greenware.draw.mesh import Mesh


def compute_normals_with_map(
    positions: Any,
    indices: Any,
    *,
    crease_deg: float | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute area-weighted vertex normals, optionally splitting vertices across sharp creases.

    Returns `(positions, normals, indices, vertex_map)` where `vertex_map[new_v]` is the source vertex index.
    When `crease_deg is None`, vertices are never duplicated and `vertex_map == np.arange(len(positions))`.
    """
    pos = np.asarray(positions, dtype=np.float64)
    idx = np.asarray(indices, dtype=np.int64)
    if pos.ndim != 2 or pos.shape[1] != 3:
        raise ValueError("positions must have shape (n, 3)")
    if idx.ndim != 2 or idx.shape[1] != 3 or len(idx) == 0:
        raise ValueError("indices must have shape (m, 3) with at least one triangle")

    tri = pos[idx]
    face_cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    face_len = np.linalg.norm(face_cross, axis=1)
    if np.any(face_len <= 1e-18):
        from greenware.draw.kinds import no_flat_triangles

        no_flat_triangles(tri)  # names the rows, with a next step
    face_unit = face_cross / face_len[:, None]

    if crease_deg is None:
        nrm = np.zeros_like(pos)
        for k in range(3):
            np.add.at(nrm, idx[:, k], face_cross)
        lens = np.linalg.norm(nrm, axis=1)
        zero = lens <= 1e-18
        if np.any(zero):
            # Fallback to the first incident face normal if opposing faces cancelled out.
            for f_i in range(len(idx)):
                for v in idx[f_i]:
                    if zero[v]:
                        nrm[v] = face_unit[f_i]
                        zero[v] = False
            nrm[zero] = (0, 0, 1)  # unreferenced vertices have no incident face
            lens = np.linalg.norm(nrm, axis=1)
        nrm /= lens[:, None]
        return pos.copy(), nrm, idx.astype(np.uint32), np.arange(len(pos), dtype=np.int64)

    c_deg = float(crease_deg)
    if not (0.0 <= c_deg <= 180.0):
        raise ValueError("crease_deg must be in [0, 180]")
    cos_thresh = math.cos(math.radians(c_deg))

    # A crease belongs to an edge. Faces touching at a single vertex have separate
    # smooth fans. A boundary or non-manifold edge also ends a fan.
    edges = {}
    incident = [[] for _ in pos]
    for face, vertices in enumerate(idx.tolist()):
        for k, v in enumerate(vertices):
            other = vertices[(k + 1) % 3]
            edges.setdefault((min(v, other), max(v, other)), []).append(face)
            incident[v].append(face)
    links = {}
    for (a, b), faces in edges.items():
        if len(faces) != 2:
            continue
        first, second = faces
        if np.dot(face_unit[first], face_unit[second]) >= cos_thresh - 1e-12:
            for v in (a, b):
                links.setdefault((v, first), []).append(second)
                links.setdefault((v, second), []).append(first)

    new_pos, new_nrm, vmap = [], [], []
    new_idx = np.empty_like(idx, dtype=np.uint32)
    for v, faces in enumerate(incident):
        remaining = set(faces)
        for seed in faces:
            if seed not in remaining:
                continue
            remaining.remove(seed)
            group, pending = [], [seed]
            while pending:
                f = pending.pop()
                group.append(f)
                for neighbor in links.get((v, f), ()):
                    if neighbor in remaining:
                        remaining.remove(neighbor)
                        pending.append(neighbor)
            acc = face_cross[group].sum(axis=0)
            length = np.linalg.norm(acc)
            out = len(new_pos)
            new_pos.append(pos[v])
            new_nrm.append(acc / length if length > 1e-18 else face_unit[seed])
            vmap.append(v)
            for face in group:
                new_idx[face, idx[face] == v] = out
    return (
        np.asarray(new_pos, dtype=np.float64),
        np.asarray(new_nrm, dtype=np.float64),
        new_idx,
        np.asarray(vmap, dtype=np.int64),
    )


def crease_ring_strips(mesh: Mesh, strip_sizes: list[int], rings: np.ndarray, caps: list[int],
                       crease_deg: float) -> Mesh:
    """Smooth connected faces using ring topology, then restore render vertices at UV seams. `rings` numbers each
    station's corners, alike where they are one point, and `caps` are the stations with a flat end."""
    stations, k = rings.shape
    next_center = int(rings.max()) + 1
    ids = []
    for e, size in enumerate(strip_sizes):
        centers = size - 2 * stations
        ids.append(np.r_[rings[:, [e, (e + 1) % k]].ravel(), np.arange(next_center, next_center + centers)])
        next_center += centers
    ids += [rings[j] for j in caps]
    topology = np.concatenate(ids)
    points = np.empty((next_center, 3))
    points[topology] = mesh.positions
    _, normals, faces, _ = compute_normals_with_map(points, topology[mesh.indices], crease_deg=crease_deg)
    corners = np.column_stack([mesh.indices.ravel(), faces.ravel()])
    render, lookup = np.unique(corners, axis=0, return_inverse=True)
    return Mesh(mesh.positions[render[:, 0]], normals[render[:, 1]], mesh.uv0[render[:, 0]],
                lookup.reshape(mesh.indices.shape).astype(np.uint32))


def box_project_uv(positions: Any, normals: Any) -> np.ndarray:
    """Triplanar box-projected UV0 coordinates in metres, scaled so the largest span fits [0, 1]."""
    pos = np.asarray(positions, dtype=np.float64)
    nrm = np.abs(np.asarray(normals, dtype=np.float64))
    lo = pos.min(axis=0)
    span = float(np.max(pos.max(axis=0) - lo))
    scale = 1.0 / span if span > 1e-12 else 1.0
    p = (pos - lo) * scale
    dom = np.argmax(nrm, axis=1)
    uv = np.empty((len(pos), 2), dtype=np.float64)
    mx = dom == 0
    my = dom == 1
    mz = dom == 2
    uv[mx] = np.column_stack([p[mx, 1], p[mx, 2]])
    uv[my] = np.column_stack([p[my, 0], p[my, 2]])
    uv[mz] = np.column_stack([p[mz, 0], p[mz, 1]])
    return uv
