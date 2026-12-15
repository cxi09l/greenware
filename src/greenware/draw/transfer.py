"""Carry the body's vertex weights out to the garment. Work in the rest pose, in metres."""
from __future__ import annotations

import numpy as np

# Trust a close point on a similarly facing patch of the body. A fold, pocket or hem can extend
# farther away. Its neighbouring matches determine the weights along the cloth, across UV seams too.
MAX_GAP = 0.08  # of the underlying part's diagonal
MIN_COSINE = 0.35


def _vertices(meshes):
    # Match the positions that reach the GLB, even across two builds with different float precision.
    return np.concatenate([m.positions for m in meshes]).astype(np.float32).astype(np.float64)


def _faces(meshes):
    offsets = np.cumsum([0] + [len(m.positions) for m in meshes])
    return np.concatenate([np.asarray(m.indices, np.int64).reshape(-1, 3) + i for m, i in zip(meshes, offsets)])


def _fill(points, faces, matched, weights):
    """Harmonic interpolation on the edge graph with measured vertices fixed. A component without
    a measurement keeps its garment's original weights. Each weld is local to this garment group."""
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.csgraph import connected_components
    from scipy.sparse.linalg import spsolve

    edges = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    edges = np.unique(np.sort(edges, axis=1), axis=0)
    a, b = edges[edges[:, 0] != edges[:, 1]].T
    value = 1 / np.linalg.norm(points[a] - points[b], axis=1)
    graph = coo_matrix((value, (a, b)), shape=(len(points), len(points))).tocsr()
    graph = graph + graph.T
    _, piece = connected_components(graph, directed=False)
    fill = ~matched & np.isin(piece, piece[matched])
    if fill.any():
        laplace = diags(np.asarray(graph.sum(axis=1)).ravel()) - graph
        left = laplace[fill][:, fill]
        right = graph[fill][:, matched] @ weights[matched]
        result = spsolve(left, right, permc_spec="MMD_AT_PLUS_A", use_umfpack=False)
        weights[fill] = np.maximum(0., result.reshape(right.shape))
    return fill


def _closest_on_each(point, triangles):
    """Barycentric coordinates and squared distance to a point on each nondegenerate face."""
    a, b, c = triangles.transpose(1, 0, 2)
    n = np.cross(b - a, c - a)
    offsets = triangles - point
    signed = np.cross(np.roll(offsets, -1, axis=1), np.roll(offsets, 1, axis=1))
    bary = np.einsum("ijk,ik->ij", signed, n) / np.einsum("ij,ij->i", n, n)[:, None]
    outside = np.flatnonzero((bary < 0).any(axis=1))
    if len(outside):
        tail = offsets[outside]
        edges = np.roll(tail, -1, axis=1) - tail
        along = np.clip(-(tail * edges).sum(axis=2) / (edges * edges).sum(axis=2), 0., 1.)
        distance = ((tail + along[:, :, None] * edges)**2).sum(axis=2)
        start = distance.argmin(axis=1)
        t = along[np.arange(len(start)), start]
        bary[outside] = 0.
        bary[outside, start] = 1. - t
        bary[outside, (start + 1) % 3] = t
    closest = np.einsum("ij,ijk->ik", bary, offsets)
    return bary, np.einsum("ij,ij->i", closest, closest)


def from_surface(full, positions):
    """Interpolate the nearest full-detail triangle on this part alone. No optional solver needed.

    A seam gets the same answer on both sides. Work on the float32 positions that reach the game.
    A vertex kept in place can copy directly. For a new one the distance to a face's box is a
    lower bound, and the distance to any point on that face is an upper bound.
    """
    from greenware.draw.skin import _quantised
    from greenware.errors import GreenwareError

    source = _vertices([full])
    points, inverse = np.unique(np.asarray(positions, np.float32), axis=0, return_inverse=True)
    points = points.astype(np.float64)
    faces = _faces([full])
    a, b, c = source[faces].transpose(1, 0, 2)
    faces = faces[np.any(np.cross(b - a, c - a) != 0., axis=1)]
    if not len(faces):
        raise GreenwareError("BAD_GEOMETRY", "the full-detail part has no surface to copy weights from",
                             "check its dimensions before adding levels")
    index = {}
    for i in np.unique(faces):
        index.setdefault(tuple(source[i]), i)
    corners = np.empty((len(points), 3), np.int64)
    shares = np.zeros((len(points), 3))
    triangles = source[faces]
    lo, hi = triangles.min(axis=1), triangles.max(axis=1)
    for i, point in enumerate(points):
        same = index.get(tuple(point))
        if same is not None:
            corners[i] = same
            shares[i, 0] = 1.
            continue
        gap = np.maximum(0., np.maximum(lo - point, point - hi))
        lower = np.einsum("ij,ij->i", gap, gap)
        seed = lower.argmin()
        upper = np.min(((triangles[seed] - point) ** 2).sum(axis=1))
        candidates = np.flatnonzero(lower <= max(upper, lower[seed]) * (1. + 1e-12))
        bary, distance = _closest_on_each(point, triangles[candidates])
        best = distance.argmin()
        corners[i] = faces[candidates[best]]
        shares[i] = bary[best]
    ids, which = np.unique(full.joints[corners], return_inverse=True)
    weights = np.zeros((len(points), len(ids)), np.float64)
    np.add.at(weights, (np.arange(len(points))[:, None, None], which), full.weights[corners] * shares[:, :, None])
    bones, packed = _quantised(weights, ids)
    return bones[inverse], packed[inverse]


def _alternate_matches(points, inverse, cloth_normals, pos, faces, norms, limit, squared, matched, near, bary):
    """Try other faces only where the nearest one fails. A second limb or a small accessory
    can be closer than the facing skin. A triangle's bounding sphere plus its allowed gap
    includes every possible match, including along a long edge far from the face's centre."""
    rejected = np.flatnonzero(~matched & (squared <= limit.max()**2))
    if not len(rejected):
        return
    from scipy.spatial import cKDTree

    centres = pos[faces].mean(axis=1)
    radius = np.linalg.norm(pos[faces] - centres[:, None], axis=2).max(axis=1) + limit
    tree = cKDTree(centres)
    reach = radius.max()
    order = inverse.argsort(kind="stable")
    cut = np.cumsum(np.r_[0, np.bincount(inverse)])
    for i in rejected:
        q = points[i]
        candidates = np.asarray(tree.query_ball_point(q, reach, return_sorted=True), dtype=np.int64)
        candidates = candidates[((centres[candidates] - q)**2).sum(axis=1) <= radius[candidates]**2]
        if not len(candidates):
            continue
        tri = faces[candidates]
        weights, distance = _closest_on_each(q, pos[tri])
        normal = np.einsum("ij,ijk->ik", weights, norms[tri])
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
        same_side = np.zeros(len(tri), dtype=bool)
        for j in order[cut[i]:cut[i + 1]]:
            same_side |= (normal @ cloth_normals[j]) >= MIN_COSINE
        distance[~same_side | (distance > limit[candidates]**2)] = np.inf
        best = int(distance.argmin())
        if np.isfinite(distance[best]):
            matched[i], near[i], bary[i] = True, tri[best], weights[best]


def transfer(body, garments):
    """Copy barycentric weights from the closest body triangle, then fill only the gaps.
    Return counts of mesh vertices, including both sides of a seam, for the sidecar."""
    from greenware.draw.skin import _quantised
    from greenware.draw.smooth import libigl
    from greenware.errors import GreenwareError

    igl = libigl(transfer=True)
    cloth = _vertices(garments)
    empty = {"matched": 0, "filled": 0, "unmatched": len(cloth)}
    if not body:
        return empty
    points, inverse = np.unique(cloth, axis=0, return_inverse=True)
    pos, faces = _vertices(body), _faces(body)
    limit = np.repeat([np.linalg.norm(np.ptp(m.positions, axis=0)) * MAX_GAP for m in body],
                      [len(m.indices) for m in body])
    u, v, w = pos[faces].transpose(1, 0, 2)
    keep = np.linalg.norm(np.cross(v - u, w - u), axis=1) > 0
    if not keep.any():
        return empty
    faces, limit = faces[keep], limit[keep]
    squared, triangle, nearest = igl.point_mesh_squared_distance(points, pos, faces)
    near = faces[triangle]
    bary = igl.barycentric_coordinates(nearest, *pos[near].transpose(1, 0, 2))
    bary = np.clip(bary, 0., 1.)
    norms = np.concatenate([m.normals for m in body])
    normal = np.einsum("ij,ijk->ik", bary, norms[near])
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    cloth_normals = np.concatenate([m.normals for m in garments])
    agreement = np.full(len(points), -1.)
    np.maximum.at(agreement, inverse, np.einsum("ij,ij->i", cloth_normals, normal[inverse]))
    matched = (squared <= limit[triangle] ** 2) & (agreement >= MIN_COSINE)
    _alternate_matches(points, inverse, cloth_normals, pos, faces, norms, limit, squared, matched, near, bary)
    if not matched.any():
        return empty
    joints = np.concatenate([m.joints for m in body])
    values = np.concatenate([m.weights for m in body])
    bones, column = np.unique(joints, return_inverse=True)
    weights = np.zeros((len(points), len(bones)))
    for k in range(3):
        source = near[matched, k]
        np.add.at(weights, (np.flatnonzero(matched)[:, None], column[source]),
                  bary[matched, k, None] * values[source])
    filled = _fill(points, inverse[_faces(garments)], matched, weights) if not matched.all() else ~matched
    use = matched | filled
    if not np.isfinite(weights[use]).all() or (weights[use].sum(axis=1) <= 0).any():
        raise GreenwareError("BAD_RECORD", "skin transfer could not fill the garment surface",
                             "remove collapsed cloth triangles or weight the garment separately")
    ids = np.zeros((len(points), 4), dtype=np.uint8)
    result = np.zeros_like(ids, dtype=np.float32)
    chosen = np.flatnonzero(use)
    for start in range(0, len(chosen), 16384):
        batch = chosen[start:start + 16384]
        ids[batch], result[batch] = _quantised(weights[batch], bones)
    start = 0
    for m in garments:
        index = inverse[start:start + len(m.positions)]
        write = use[index]
        m.joints[write] = ids[index[write]]
        m.weights[write] = result[index[write]]
        start += len(index)
    return {"matched": int(matched[inverse].sum()), "filled": int(filled[inverse].sum()),
            "unmatched": int((~use[inverse]).sum())}
