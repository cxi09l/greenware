"""Replace surface loops, sample patch attributes and check delivered skin in motion.

Authoring helpers, independent of the builder. Positions in metres, no duplicated
seam vertex in a loop, and one consistent starting landmark and circulation.
"""
from __future__ import annotations

from dataclasses import dataclass
from numbers import Integral

import numpy as np


def _points(values, minimum, label):
    a = np.asarray(values, dtype=np.float64)
    if a.ndim != 2 or a.shape[1] != 3 or len(a) < minimum or not np.isfinite(a).all():
        raise ValueError(f"{label} must have at least {minimum} finite xyz positions")
    return a


def _indices(a, size, label, *, minimum=1):
    a = np.asarray(a)
    if (a.ndim != 1 or len(a) < minimum or a.dtype.kind not in "iu" or (a < 0).any()
            or (a >= size).any() or len(np.unique(a)) != len(a)):
        raise ValueError(f"{label} needs {minimum} or more distinct valid integer indices")
    return a.astype(np.int64)


@dataclass(frozen=True)
class Samples:
    """Interpolation from two neighbours on a loop, or three on a triangle."""

    positions: np.ndarray
    source_ids: np.ndarray
    fractions: np.ndarray
    distance_m: np.ndarray
    source_count: int

    def sample(self, values, *, unit=False):
        """Transfer continuous scalar or vector columns. Never interpolate integer labels or joint IDs."""
        values = np.asarray(values)
        if (values.ndim not in (1, 2) or len(values) != self.source_count
                or values.dtype.kind not in "iuf" or not np.isfinite(values).all()):
            raise ValueError("provide a finite scalar or vector per source vertex")
        result = np.einsum("ij,ij...->i...", self.fractions, values[self.source_ids])
        if unit:
            if result.ndim != 2:
                raise ValueError("normalisation needs vectors")
            length = np.linalg.norm(result, axis=1, keepdims=True)
            if np.any(length < 1e-12):
                raise ValueError("opposing directions cancel at a sample. Separate the source patches")
            result /= length
        return result


@dataclass(frozen=True)
class Loop(Samples):
    """New perimeter and the new vertex indices corresponding to the source pins."""

    pins: np.ndarray


def resample_loop(positions, count, *, pins=()):
    """Distribute count samples by arc length while retaining specified vertices exactly.

    Vertex zero, the seam, is always pinned. Each arc gets at least one edge.
    Additional edges go to the arc with the longest current edge. Order breaks ties.
    """
    import heapq
    from greenware.record.limits import LIMITS

    a = _points(positions, 3, "loop")
    if isinstance(count, bool) or not isinstance(count, Integral) or count < 3:
        raise ValueError("count must be an integer of at least three")
    if count > LIMITS["mesh_vertices"]:
        raise ValueError("count exceeds the mesh vertex budget")
    given = np.asarray(pins)
    locks = (_indices(given, len(a), "pins") if given.shape != (0,)
             else np.empty(0, np.int64))
    stops = np.unique(np.r_[0, locks, len(a)])
    if count < len(stops) - 1:
        raise ValueError("count cannot be smaller than the number of pins including the seam")
    lengths = np.linalg.norm(np.roll(a, -1, axis=0) - a, axis=1)
    distances = np.r_[0., np.cumsum(lengths)]
    if not np.isfinite(distances).all() or (np.diff(distances) <= 0).any():
        raise ValueError("remove zero-length edges and repeated endpoints from a loop")
    arcs = np.diff(distances[stops])
    edges = np.ones(len(arcs), dtype=np.int64)
    if len(arcs) == 1:
        edges[0] = count
    else:
        queue = [(-v, j) for j, v in enumerate(arcs)]
        heapq.heapify(queue)
        for _ in range(int(count) - len(arcs)):
            _, j = heapq.heappop(queue)
            edges[j] += 1
            heapq.heappush(queue, (-arcs[j] / edges[j], j))
    targets = np.concatenate([distances[i] + np.arange(n) * (d / n)
                              for i, d, n in zip(stops[:-1], arcs, edges)])
    left = np.minimum(np.searchsorted(distances, targets, side="right") - 1, len(a) - 1)
    t = np.clip((targets - distances[left]) / lengths[left], 0., 1.)
    ids = np.stack((left, (left + 1) % len(a)), axis=1)
    fractions = np.stack((1. - t, t), axis=1)
    p = np.einsum("ij,ijk->ik", fractions, a[ids])
    return Loop(p, ids, fractions, np.zeros(len(p)), len(a), np.r_[0, edges.cumsum()[:-1]])


def bridge_loops(first, second, *, pins=(), flip=False):
    """Triangulate a strip between disjoint cyclic lists of vertex IDs.

    The edge at index zero joins the two seam vertices. Optional pairs of matching
    *offsets* after zero force edges at further landmarks. The loops must circulate
    the same way. Across equal spans every pair of steps is one split quad.
    """
    a = _indices(first, 2**63 - 1, "first loop", minimum=3)
    b = _indices(second, 2**63 - 1, "second loop", minimum=3)
    if np.intersect1d(a, b).size:
        raise ValueError("use disjoint vertex indices on adjacent loops")
    pairs = np.asarray(pins)
    if pairs.shape == (0,):
        pairs = np.empty((0, 2), np.int64)
    if (pairs.ndim != 2 or pairs.shape[1] != 2 or pairs.dtype.kind not in "iu"
            or (pairs < 1).any() or (pairs >= [len(a), len(b)]).any()):
        raise ValueError("pins must pair loop offsets after zero and before the seam")
    limits = np.vstack(([0, 0], pairs, [len(a), len(b)])).astype(np.int64)
    if (np.diff(limits, axis=0) < 1).any():
        raise ValueError("matching pins must be strictly increasing on both loops")
    faces = []
    for (start, base), (end, top) in zip(limits[:-1], limits[1:]):
        m, n = int(end - start), int(top - base)
        i = j = 0
        while i < m or j < n:
            x, y = (start + i) % len(a), (base + j) % len(b)
            if (2 * i + 1) * n <= (2 * j + 1) * m:
                faces.append((a[x], a[(x + 1) % len(a)], b[y]))
                i += 1
            else:
                faces.append((a[x], b[(y + 1) % len(b)], b[y]))
                j += 1
    f = np.array(faces, dtype=np.int64)
    return f[:, ::-1].copy() if flip else f


def project_surface(positions, indices, targets, *, max_distance):
    """Find nearest points on one chosen source patch. Requires Greenware's skin extra.

    Refuse the entire transfer if any target is farther away than max_distance metres.
    Supply only faces on the intended side. Do not project across independent layers.
    """
    from greenware.draw.smooth import libigl

    source = _points(positions, 3, "source")
    target = _points(targets, 1, "targets")
    faces = np.asarray(indices)
    if (faces.ndim != 2 or faces.shape[1] != 3 or not len(faces) or faces.dtype.kind not in "iu"
            or faces.min() < 0 or faces.max() >= len(source)):
        raise ValueError("indices must contain valid triangles in the source")
    if (np.ndim(max_distance) or isinstance(max_distance, (bool, np.bool_))
            or np.asarray(max_distance).dtype.kind not in "iuf"
            or not np.isfinite(max_distance) or max_distance < 0):
        raise ValueError("max_distance is a finite nonnegative length in metres")
    faces = np.ascontiguousarray(faces, np.int64)
    a, b, c = source[faces].transpose(1, 0, 2)
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    if (area <= 0.).any() or not np.isfinite(area).all():
        raise ValueError("remove degenerate triangles before projecting")
    igl = libigl(transfer=True)
    squared, face, hit = igl.point_mesh_squared_distance(target, source, faces)
    distance = np.sqrt(np.maximum(squared, 0.))
    if not np.isfinite(distance).all() or distance.max() > max_distance:
        i = distance.argmax()
        raise ValueError(f"target {i} at {distance[i]:.8g} m exceeds max_distance {max_distance} m")
    ids = faces[face]
    bary = igl.barycentric_coordinates(hit, *source[ids].transpose(1, 0, 2))
    if not np.isfinite(bary).all() or (bary < -1.e-6).any() or (bary > 1.000001).any():
        raise ValueError("unstable projection. Check for needle triangles or reduce the patch")
    bary = bary.clip(0., 1.)
    bary /= bary.sum(axis=1, keepdims=True)
    # Verify what a caller would *actually* reconstruct. A nearly collinear
    # triangle can yield plausible fractions at a very different position.
    sampled = np.einsum("ij,ijk->ik", bary, source[ids])
    tolerance = 1.e-10 * np.maximum(1., np.max(np.abs(source[ids]), axis=(1, 2)))
    if np.any(np.linalg.norm(sampled - hit, axis=1) > tolerance):
        raise ValueError("unstable projection. Remove needle triangles from the patch")
    distance = np.linalg.norm(sampled - target, axis=1)
    if distance.max() > max_distance:
        raise ValueError(f"sample at target {distance.argmax()} exceeds max_distance {max_distance} m")
    return Samples(sampled, ids, bary, distance, len(source))


@dataclass(frozen=True)
class MotionProblem:
    """One clip and one part that failed the facing margin at one or more sampled poses.

    Face numbers index this level's part.indices, starting at zero. They are the union
    across sampled poses. Times are seconds from the start of the clip.
    """

    clip: str
    part_id: int
    group: str
    first_s: float
    peak_s: float
    failed_poses: int
    peak_faces: int
    faces: tuple[int, ...]


@dataclass(frozen=True)
class MotionAudit:
    """Counts are per sampled pose, even if several parts failed at the same time."""

    poses: int
    failed_poses: int
    problems: tuple[MotionProblem, ...]


def _motion_arrays(parts, bone_count):
    from types import SimpleNamespace

    triangles = []
    start = 0
    for p in parts:
        n = len(p.positions)
        if (not n or p.positions.shape != (n, 3) or p.normals.shape != (n, 3)
                or p.joints is None or p.weights is None
                or p.joints.shape != (n, 4) or p.weights.shape != (n, 4)
                or p.joints.dtype.kind not in "iu" or (p.joints < 0).any()
                or (p.joints >= bone_count).any() or (p.weights < 0).any()
                or not np.allclose(p.weights.sum(axis=1), 1., atol=1.e-6, rtol=0.)):
            raise ValueError(f"part {p.id} needs valid joints and nonnegative weights summing to one")
        if (not len(p.indices) or p.indices.shape != (len(p.indices), 3)
                or p.indices.dtype.kind not in "iu" or (p.indices < 0).any() or (p.indices >= n).any()):
            raise ValueError(f"part {p.id} needs triangles indexing its own vertices")
        triangles.append(p.indices.astype(np.int64) + start)
        start += n
    mesh = SimpleNamespace(**{field: np.concatenate([getattr(p, field) for p in parts])
                              for field in ("positions", "normals", "weights", "joints")})
    if not np.isfinite(mesh.positions).all() or not np.isfinite(mesh.normals).all():
        raise ValueError("positions and normals must be finite")
    return mesh, np.concatenate(triangles), np.cumsum([0] + [len(t) for t in triangles])


def _samples(times, steps):
    for left, right in zip(times, times[1:]):
        for step in range(steps):
            yield float(left) + (float(right) - float(left)) * step / steps
    yield float(times[-1])


def audit_motion(asset, *, clips=None, parts=None, substeps=2) -> MotionAudit:
    """Check posed triangle facing on one level from greenware.read.

    Clips may be a name or a sequence of names. Parts are a sequence of part
    numbers or unambiguous group names. Omit either to check all. Sample each
    key once and divide each interval into substeps equal segments. This checks
    the delivered skin using float32 arithmetic, not engine-specific rounding,
    cloth contact or unsampled times. No files or source arrays are changed.
    """
    from greenware.draw.kinds import _against_normals
    from greenware.levels.guided import _skin

    if isinstance(substeps, bool) or not isinstance(substeps, Integral) or substeps < 1:
        raise ValueError("substeps must be a positive integer (1 checks keys only)")
    if not asset.clips:
        raise ValueError("read a rigged asset with at least one clip")
    available = {clip.name: clip.times for clip in asset._skin.clips}
    if isinstance(clips, str):
        clips = (clips,)
    names = tuple(available if clips is None else clips)
    if (not names or any(not isinstance(n, str) or n not in available for n in names)
            or len(set(names)) != len(names)):
        raise ValueError(f"choose distinct clip names from {tuple(available)}")
    if isinstance(parts, (str, bytes)):
        raise ValueError("give a list of part numbers or unique group names")
    selected = list(asset.parts) if parts is None else [asset.part(p) for p in parts]
    if not selected or len({p.id for p in selected}) != len(selected):
        raise ValueError("choose at least one part and name each part only once")
    mesh, triangles, offsets = _motion_arrays(selected, len(asset.bones))
    problems = []
    poses = failed = 0
    for name in names:
        affected = np.zeros(len(triangles), dtype=bool)
        counts = np.zeros(len(selected), dtype=np.int64)
        peak = np.zeros_like(counts)
        first_at = np.zeros(len(selected))
        peak_at = first_at.copy()
        for t in _samples(available[name], int(substeps)):
            try:
                with np.errstate(over="raise", invalid="raise"):
                    points, directions = _skin(mesh, asset.pose(name, t)[:, :3], normals=True, dtype=np.float32)
                    if not np.isfinite(points).all() or not np.isfinite(directions).all():
                        raise FloatingPointError("non-finite skin")
                    bad = _against_normals(points, directions, triangles)
            except FloatingPointError as exc:
                raise ValueError(f"non-finite float32 result at {name!r}, {t:g} seconds") from exc
            poses += 1
            if not len(bad):
                continue
            failed += 1
            affected[bad] = True
            # The facing check returns sorted triangle indices. Count the range
            # for each part without a triangle-to-part array per frame.
            now = np.diff(np.searchsorted(bad, offsets))
            first_at[(counts == 0) & (now > 0)] = t
            counts += now > 0
            peak_at[now > peak] = t
            np.maximum(peak, now, out=peak)
        for i in np.flatnonzero(counts):
            part = selected[i]
            faces = np.flatnonzero(affected[offsets[i]:offsets[i + 1]])
            problems.append(MotionProblem(name, int(part.id), part.group, float(first_at[i]),
                                          float(peak_at[i]), int(counts[i]), int(peak[i]),
                                          tuple(map(int, faces))))
    return MotionAudit(poses, failed, tuple(problems))
