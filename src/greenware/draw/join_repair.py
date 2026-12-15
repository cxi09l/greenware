"""One bounded retry for a join with a numerical facing sliver."""
from __future__ import annotations

import numpy as np

JOIN_PRECISION_M = 1e-6
MAX_RETRY_FACES = 100_000
MAX_SURFACE_PAIRS = 20_000_000
UV_PRECISION = 5e-4


def micro_edge_slivers(triangles: np.ndarray) -> bool:
    if not len(triangles):
        return False
    sides = np.linalg.norm(np.roll(triangles, -1, axis=1) - triangles, axis=2)
    short, long = sides.min(axis=1), sides.max(axis=1)
    return bool(np.all((short <= JOIN_PRECISION_M) & (long > 100 * short)))


def _faces(out) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    props = np.asarray(out.vert_properties)
    return props[:, :3].astype(np.float64), props[:, 3:6].astype(np.float64), np.asarray(out.tri_verts)


def _bad_faces(positions, normals, faces):
    from greenware.draw.kinds import _against_normals

    size = np.linalg.norm(normals, axis=1, keepdims=True)
    if np.any(size <= 1e-12) or not np.all(np.isfinite(size)):
        return None
    return _against_normals(positions, normals / size, faces)


def _closed(positions: np.ndarray, faces: np.ndarray) -> bool:
    """Check the emitted float32 topology, including split render vertices."""
    _, welded = np.unique(positions, axis=0, return_inverse=True)
    ids = welded.ravel()[faces]
    start, end = ids.ravel(), ids[:, [1, 2, 0]].ravel()
    order = np.lexsort((np.maximum(start, end), np.minimum(start, end)))
    a, b = start[order], end[order]
    if len(a) % 2 or np.any(a == b):
        return False
    pairs = np.column_stack([np.minimum(a, b)[::2], np.maximum(a, b)[::2]])
    return bool(np.array_equal(a[::2], b[1::2]) and np.array_equal(b[::2], a[1::2])
                and np.all(np.any(pairs[1:] != pairs[:-1], axis=1)))


def _sorted_corners(triangles: np.ndarray) -> np.ndarray:
    order = np.lexsort(tuple(triangles[:, :, i] for i in reversed(range(triangles.shape[2]))), axis=1)
    return np.take_along_axis(triangles, order[:, :, None], axis=1).reshape(len(triangles), triangles.shape[1] * triangles.shape[2])


def _source_ids(mesh) -> np.ndarray:
    counts = np.diff(np.asarray(mesh.run_index)) // 3
    return np.repeat(np.asarray(mesh.run_original_id), counts)


def _run_faces(mesh, protected: set[int]) -> dict[int, np.ndarray]:
    """Exact full vertex data on the output faces of an attributed operand."""
    props, triangles = np.asarray(mesh.vert_properties), np.asarray(mesh.tri_verts)
    source_ids = _source_ids(mesh)
    result = {}
    for ident in protected:
        selected = triangles[source_ids == ident]
        if len(selected):
            result[ident] = _sorted_corners(props[selected])
    return result


def _surface(mesh) -> np.ndarray:
    """Triangle positions, UVs and source operand IDs at each corner."""
    data = np.asarray(mesh.vert_properties, dtype=np.float64)
    faces = data[np.asarray(mesh.tri_verts)]
    source = np.broadcast_to(_source_ids(mesh)[:, None, None], (len(faces), 3, 1))
    return np.concatenate([faces[:, :, :3], faces[:, :, 6:8], source], axis=2)


def _changed_faces(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    key = np.concatenate([_sorted_corners(a), _sorted_corners(b)])
    _, kinds = np.unique(key, axis=0, return_inverse=True)
    ids, other = kinds.ravel()[:len(a)], kinds.ravel()[len(a):]
    return a[~np.isin(ids, other)], b[~np.isin(other, ids)]


def _near_surface(changed: np.ndarray, expected: np.ndarray, *, check_uv: bool = False) -> bool:
    from greenware.measure.surface import point_faces

    precision = JOIN_PRECISION_M
    samples = np.concatenate([changed, (changed + np.roll(changed, -1, axis=1)) / 2,
                              changed.mean(axis=1, keepdims=True)], axis=1)
    points = np.unique(samples.reshape(-1, samples.shape[-1]), axis=0)
    if len(points) * len(expected) > MAX_SURFACE_PAIRS:
        return False
    source = expected[:, 0, 5]
    coords = expected[:, :, :3]
    lower, upper = coords.min(axis=1) - precision, coords.max(axis=1) + precision
    for sample in points:
        point, uv, ident = sample[:3], sample[3:5], sample[5]
        nearby = np.all((lower <= point) & (point <= upper), axis=1)
        if check_uv:
            nearby &= source == ident
        if not nearby.any():
            return False
        close = point_faces(point, coords[nearby]) <= precision**2
        if not close.any() or (check_uv and not _uv_matches(point, uv, expected[nearby][close])):
            return False
    return True


def _uv_matches(point: np.ndarray, uv: np.ndarray, triangles: np.ndarray) -> bool:
    """Compare UV on the nearby face with the same source, even across a wrapped seam."""
    base = triangles[:, 0, :3]
    u, v = triangles[:, 1, :3] - base, triangles[:, 2, :3] - base
    offset = point - base
    normal = np.cross(u, v)
    square = np.einsum("ij,ij->i", normal, normal)
    w1 = np.einsum("ij,ij->i", np.cross(offset, v), normal) / square
    w2 = np.einsum("ij,ij->i", np.cross(u, offset), normal) / square
    weights = np.clip(np.column_stack([1 - w1 - w2, w1, w2]), 0, 1)
    weights /= weights.sum(axis=1, keepdims=True)
    mapped = np.einsum("ij,ijk->ik", weights, triangles[:, :, 3:5])
    return bool(np.any(np.max(np.abs(mapped - uv), axis=1) <= UV_PRECISION))


def retry_join(result, operands, meshes):
    """Keep the original result unless all checks for a micron-scale retry hold."""
    import manifold3d as m3

    original = result.to_mesh()
    p, n, indices = _faces(original)
    if not len(indices):
        return original
    bad = _bad_faces(p, n, indices)
    if bad is None or not micro_edge_slivers(p[indices[bad]]):
        return original
    if max(len(indices), sum(mesh.triangles for mesh in meshes)) > MAX_RETRY_FACES or not _closed(p, indices):
        return original
    for mesh in meshes:
        wrong = _bad_faces(mesh.positions, mesh.normals, mesh.indices)
        if wrong is None or len(wrong):
            return original

    protected = {solid.original_id() for solid, mesh in zip(operands, meshes)
                 if mesh.colors is not None or mesh.values}
    prepared = [solid if solid.original_id() in protected else solid.set_tolerance(JOIN_PRECISION_M)
                for solid in operands]
    repaired = m3.Manifold.batch_boolean(prepared, m3.OpType.Add)
    if repaired.status() != m3.Error.NoError:
        return original
    out = repaired.to_mesh()
    pos, normals, faces = _faces(out)
    wrong = _bad_faces(pos, normals, faces)
    if wrong is None or len(wrong) or not len(faces) or not _closed(pos, faces):
        return original
    if (np.max(abs(p.min(axis=0) - pos.min(axis=0))) > JOIN_PRECISION_M
            or np.max(abs(p.max(axis=0) - pos.max(axis=0))) > JOIN_PRECISION_M
            or abs(result.volume() - repaired.volume()) > result.surface_area() * JOIN_PRECISION_M):
        return original
    if sorted(piece.genus() for piece in result.decompose()) != sorted(piece.genus() for piece in repaired.decompose()):
        return original

    before, after = _run_faces(original, protected), _run_faces(out, protected)
    if before.keys() != after.keys():
        return original
    for ident, rows in before.items():
        if not np.array_equal(np.unique(rows, axis=0), np.unique(after[ident], axis=0)):
            return original

    a, b = _surface(original), _surface(out)
    lost, gained = _changed_faces(a, b)
    if not (_near_surface(lost, b) and _near_surface(gained, a)):
        return original

    # The original facing sliver is not a reliable UV reference at the seam. Each changed output
    # face must instead sample the actual authored surface, keeping the operand that supplied it.
    authored = []
    for solid, mesh in zip(operands, meshes):
        positions = mesh.positions.astype(np.float32)
        uv = mesh.uv0.astype(np.float32)
        ids = np.full((len(positions), 1), solid.original_id())
        authored.append(np.column_stack([positions, uv, ids])[mesh.indices])
    if not _near_surface(gained, np.concatenate(authored), check_uv=True):
        return original
    return out