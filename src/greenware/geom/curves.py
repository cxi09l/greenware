"""Pure-NumPy 3D curves, parallel-transport frames, and bone-direction helpers."""
from __future__ import annotations

import math
from typing import Any

import numpy as np


def _as_points(points: Any, dim: int = 3) -> np.ndarray:
    arr = np.asarray(points, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] != dim:
        raise ValueError(f"expected points with shape (n, {dim}), got {arr.shape}")
    if not np.all(np.isfinite(arr)):
        raise ValueError("curve points must be finite numbers")
    return arr


def rounded_path(points: Any, radius: float, *, steps: int = 8, closed: bool = False) -> np.ndarray:
    """Replace corners of a 2D or 3D polyline with tangent arcs of the given radius.

    Each arc has `steps` equal-angle segments. Open endpoints stay put; a closed result does not repeat
    its first point. A radius that makes adjacent bends overlap is refused rather than reduced.
    """
    pts = np.asarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] not in (2, 3):
        raise ValueError("rounded_path expects points of shape (n, 2) or (n, 3)")
    if not np.all(np.isfinite(pts)):
        raise ValueError("rounded_path points must be finite")
    if not isinstance(closed, bool):
        raise ValueError("rounded_path closed must be True or False")
    if len(pts) < (3 if closed else 2):
        raise ValueError(f"rounded_path needs at least {3 if closed else 2} points")
    if (isinstance(radius, (bool, np.bool_)) or not isinstance(radius, (int, float, np.floating, np.integer))
            or not math.isfinite(radius) or radius <= 0):
        raise ValueError("rounded_path radius must be a positive finite length")
    if isinstance(steps, (bool, np.bool_)) or not isinstance(steps, (int, np.integer)) or steps < 2:
        raise ValueError("rounded_path steps must be a whole number of at least 2 per bend")

    dim = pts.shape[1]
    if dim == 2:
        pts = np.column_stack([pts, np.zeros(len(pts))])
    if closed and np.array_equal(pts[0], pts[-1]):
        pts = pts[:-1]
        if len(pts) < 3:
            raise ValueError("rounded_path needs at least 3 distinct points for a closed path")

    runs = np.diff(np.vstack([pts, pts[:1]]) if closed else pts, axis=0)
    lengths = np.linalg.norm(runs, axis=1)
    if np.any(lengths == 0):
        raise ValueError("rounded_path has repeated neighbouring points; give each path point once")
    unit = runs / lengths[:, None]
    trims = np.zeros(len(pts))
    bends = []
    for i in (range(len(pts)) if closed else range(1, len(pts) - 1)):
        into, out = unit[i - 1], unit[i]
        axis = np.cross(into, out)
        sine, cosine = np.linalg.norm(axis), float(into @ out)
        if sine <= 1e-12:
            if cosine < 0:
                raise ValueError(f"rounded_path turns straight back at point {i}; give it a corner to round")
            continue
        angle = math.atan2(sine, cosine)
        trims[i] = radius * math.tan(angle / 2)
        bends.append((i, axis / sine, angle))

    with np.errstate(over="ignore"):
        remaining = lengths - (trims + np.roll(trims, -1))[:len(lengths)]
    tolerance = 8 * np.finfo(float).eps * lengths
    if np.any(remaining < -tolerance):
        segment = int(np.argmin(remaining))
        raise ValueError(f"rounded_path bends overlap along segment {segment}; reduce the radius or lengthen that segment")
    arcs = [point[None, :] for point in pts]
    for i, axis, angle in bends:
        into, out = unit[i - 1], unit[i]
        radial = -radius * np.cross(axis, into)
        start = pts[i] - trims[i] * into
        center = start - radial
        a = np.linspace(0, angle, steps + 1)
        arc_points = center + np.cos(a[:, None]) * radial + np.sin(a[:, None]) * np.cross(axis, radial)
        arc_points[0] = start
        arc_points[-1] = pts[i] + trims[i] * out
        arcs[i] = arc_points

    # Adjacent tangent arcs may meet exactly. Keep the shared point just once for sweep.
    for j in np.flatnonzero(np.abs(remaining) <= tolerance):
        k = (j + 1) % len(pts)
        arcs[k] = arcs[k][1:]
    return np.concatenate(arcs)[:, :dim]


def catmull_rom(points: Any, samples: int = 32, *, closed: bool = False, alpha: float = 0.5) -> np.ndarray:
    """Evaluate a centripetal Catmull-Rom spline through 2D or 3D control points.

    Returns an array of shape `(samples, d)` (for `closed=False`, starts at `points[0]` and ends at
    `points[-1]`; for `closed=True`, samples uniformly around the loop without duplicating the first point).
    """
    pts = np.asarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] not in (2, 3):
        raise ValueError(f"catmull_rom expects shape (n, 2) or (n, 3), got {pts.shape}")
    if not np.all(np.isfinite(pts)):
        raise ValueError("catmull_rom points must be finite")
    min_pts = 3 if closed else 2
    if len(pts) < min_pts:
        raise ValueError(f"catmull_rom needs at least {min_pts} points")
    if samples < 2:
        raise ValueError("catmull_rom samples must be at least 2")
    if not (0.0 <= alpha <= 1.0):
        raise ValueError("catmull_rom alpha must be in [0, 1]")

    n = len(pts)
    if closed:
        ctrl = np.vstack([pts[-1:], pts, pts[:2]])
        n_segs = n
    else:
        p_start = 2.0 * pts[0] - pts[1]
        p_end = 2.0 * pts[-1] - pts[-2]
        ctrl = np.vstack([p_start[None, :], pts, p_end[None, :]])
        n_segs = n - 1

    def eval_seg(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray, p3: np.ndarray, u: float) -> np.ndarray:
        def dt(a: np.ndarray, b: np.ndarray) -> float:
            d = float(np.linalg.norm(b - a))
            return max(d ** alpha, 1e-9)

        t0 = 0.0
        t1 = t0 + dt(p0, p1)
        t2 = t1 + dt(p1, p2)
        t3 = t2 + dt(p2, p3)
        t = t1 + u * (t2 - t1)

        a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
        a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
        a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
        b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
        b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
        return (t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2

    if closed:
        us = np.linspace(0.0, float(n_segs), samples, endpoint=False)
    else:
        us = np.linspace(0.0, float(n_segs), samples, endpoint=True)

    out = np.empty((samples, pts.shape[1]), dtype=np.float64)
    for k, s in enumerate(us):
        seg = min(int(math.floor(s)), n_segs - 1)
        u = s - seg
        out[k] = eval_seg(ctrl[seg], ctrl[seg + 1], ctrl[seg + 2], ctrl[seg + 3], u)
    return out


def bezier(points: Any, samples: int = 32) -> np.ndarray:
    """Evaluate a Bezier curve of arbitrary degree via De Casteljau's algorithm."""
    pts = np.asarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] not in (2, 3) or len(pts) < 2:
        raise ValueError("bezier needs at least 2 points of shape (n, 2) or (n, 3)")
    if not np.all(np.isfinite(pts)):
        raise ValueError("bezier points must be finite")
    if samples < 2:
        raise ValueError("bezier samples must be at least 2")
    ts = np.linspace(0.0, 1.0, samples)
    out = np.empty((samples, pts.shape[1]), dtype=np.float64)
    for k, t in enumerate(ts):
        work = pts.copy()
        for _ in range(1, len(pts)):
            work = (1.0 - t) * work[:-1] + t * work[1:]
        out[k] = work[0]
    return out


def arc(
    radius: float,
    start_deg: float = 0.0,
    end_deg: float = 90.0,
    samples: int = 16,
    *,
    center: Any = (0.0, 0.0, 0.0),
    plane: str = "xy",
) -> np.ndarray:
    """Circular arc in the 'xy', 'xz', or 'yz' plane, returning `(samples, 3)` points."""
    r = float(radius)
    if not (math.isfinite(r) and r > 0.0):
        raise ValueError("arc radius must be greater than 0")
    if samples < 2:
        raise ValueError("arc samples must be at least 2")
    if plane not in ("xy", "xz", "yz"):
        raise ValueError("arc plane must be 'xy', 'xz' or 'yz'")
    c = np.asarray(center, dtype=np.float64).reshape(3)
    if not np.all(np.isfinite(c)):
        raise ValueError("arc center must be three finite numbers")
    ang = np.radians(np.linspace(float(start_deg), float(end_deg), samples))
    ca, sa = r * np.cos(ang), r * np.sin(ang)
    zeros = np.zeros_like(ang)
    if plane == "xy":
        pts = np.column_stack([ca, sa, zeros])
    elif plane == "xz":
        pts = np.column_stack([ca, zeros, sa])
    else:
        pts = np.column_stack([zeros, ca, sa])
    return pts + c


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    if n <= 1e-12:
        raise ValueError("path has coincident consecutive points")
    return v / n


def parallel_frames(path: Any, *, closed: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Rotation-minimizing right-handed frames `(T, N, B)` along a 3D polyline.

    For every station `i`, `N[i] x B[i] == T[i]` (right-handed, matching `draw_loft`). When `closed=True`,
    any holonomy twist around the loop is distributed evenly so the last frame meets the first seamlessly.
    """
    pts = _as_points(path, 3)
    s = len(pts)
    if s < (3 if closed else 2):
        raise ValueError(f"parallel_frames needs at least {3 if closed else 2} points")

    tangents = np.zeros((s, 3), dtype=np.float64)
    if closed:
        for i in range(s):
            d_prev = _unit(pts[i] - pts[(i - 1) % s])
            d_next = _unit(pts[(i + 1) % s] - pts[i])
            avg = d_prev + d_next
            tangents[i] = _unit(avg) if np.linalg.norm(avg) > 1e-10 else d_next
    else:
        tangents[0] = _unit(pts[1] - pts[0])
        tangents[-1] = _unit(pts[-1] - pts[-2])
        for i in range(1, s - 1):
            d_prev = _unit(pts[i] - pts[i - 1])
            d_next = _unit(pts[i + 1] - pts[i])
            avg = d_prev + d_next
            tangents[i] = _unit(avg) if np.linalg.norm(avg) > 1e-10 else d_next

    normals = np.zeros((s, 3), dtype=np.float64)
    binormals = np.zeros((s, 3), dtype=np.float64)

    t0 = tangents[0]
    ref = np.array([1.0, 0.0, 0.0]) if abs(t0[2]) > 0.9 else np.array([0.0, 0.0, 1.0])
    if abs(t0[2]) > 0.9:
        n0 = ref - np.dot(ref, t0) * t0
        n0 /= np.linalg.norm(n0)
        b0 = np.cross(t0, n0)
    else:
        b0 = ref - np.dot(ref, t0) * t0
        b0 /= np.linalg.norm(b0)
        n0 = np.cross(b0, t0)
        n0 /= np.linalg.norm(n0)
    normals[0] = n0
    binormals[0] = b0

    def transport(t_a: np.ndarray, t_b: np.ndarray, n_a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        cross = np.cross(t_a, t_b)
        sin_a = float(np.linalg.norm(cross))
        cos_a = float(np.clip(np.dot(t_a, t_b), -1.0, 1.0))
        if sin_a > 1e-10:
            axis = cross / sin_a
            angle = math.atan2(sin_a, cos_a)
            ca, sa = math.cos(angle), math.sin(angle)
            n_b = n_a * ca + np.cross(axis, n_a) * sa + axis * (np.dot(axis, n_a) * (1.0 - ca))
        elif cos_a < 0.0:
            n_b = -n_a
        else:
            n_b = n_a.copy()
        n_b = n_b - np.dot(n_b, t_b) * t_b
        n_b /= np.linalg.norm(n_b)
        b_b = np.cross(t_b, n_b)
        b_b /= np.linalg.norm(b_b)
        return n_b, b_b

    for i in range(1, s):
        normals[i], binormals[i] = transport(tangents[i - 1], tangents[i], normals[i - 1])

    if closed:
        n_wrap, _ = transport(tangents[-1], tangents[0], normals[-1])
        cos_w = float(np.clip(np.dot(n_wrap, normals[0]), -1.0, 1.0))
        sin_w = float(np.dot(np.cross(n_wrap, normals[0]), tangents[0]))
        residual = math.atan2(sin_w, cos_w)
        if abs(residual) > 1e-10:
            segs = np.linalg.norm(np.diff(np.vstack([pts, pts[:1]]), axis=0), axis=1)
            cum = np.r_[0.0, np.cumsum(segs[:-1])]
            total = float(segs.sum())
            for i in range(1, s):
                theta = residual * (cum[i] / total)
                ct, st = math.cos(theta), math.sin(theta)
                n_i, b_i = normals[i].copy(), binormals[i].copy()
                normals[i] = ct * n_i + st * b_i
                binormals[i] = -st * n_i + ct * b_i

    return tangents, normals, binormals


def circle_frames(
    radius: float,
    count: int,
    *,
    center: Any = (0.0, 0.0, 0.0),
    axis: str = "z",
    start_deg: float = 0.0,
) -> tuple[np.ndarray, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """`count` places evenly around a circle about `axis`, with their frames: `(points, (T, N, B))`.

    Pass both to place_copies(..., at=points, frames=frames). The first place is at `start_deg` from +X for axis
    'z', from +Y for 'x' and from +Z for 'y'; the rest follow counter-clockwise seen from the axis's + end.
    T runs along the circle, N points to the centre and B along the axis, so each copy's +X follows the circle,
    its +Z points along the axis and its front (-Y) faces outwards.
    """
    r = float(radius)
    if not (math.isfinite(r) and r > 0.0):
        raise ValueError("circle_frames radius must be greater than 0")
    if isinstance(count, bool) or not isinstance(count, (int, np.integer)) or count < 1:
        raise ValueError("circle_frames count must be a whole number, 1 or more")
    bases = {"x": ((0, 1, 0), (0, 0, 1), (1, 0, 0)), "y": ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
             "z": ((1, 0, 0), (0, 1, 0), (0, 0, 1))}
    if axis not in bases:
        raise ValueError("circle_frames axis must be 'x', 'y' or 'z'")
    if not math.isfinite(float(start_deg)):
        raise ValueError("circle_frames start_deg must be a finite number of degrees")
    c = np.asarray(center, dtype=np.float64).reshape(-1)
    if c.shape != (3,) or not np.all(np.isfinite(c)):
        raise ValueError("circle_frames center must be three finite numbers")
    u, v, w = (np.asarray(b, dtype=np.float64) for b in bases[axis])
    ang = np.radians(float(start_deg) + np.arange(int(count), dtype=np.float64) * (360.0 / int(count)))
    cos, sin = np.cos(ang)[:, None], np.sin(ang)[:, None]
    out = cos * u + sin * v
    points = c + r * out
    tangents = -sin * u + cos * v
    binormals = np.tile(w, (int(count), 1))
    return points, (tangents, -out, binormals)


def bone_world_frame(parent_frame: np.ndarray | None, *, at: Any = None, toward: Any = None,
                     parent_length: float = 0.0) -> np.ndarray:
    """Compute a bone's 4x4 asset-frame matrix from its parent bone's 4x4 frame (matches Greenware's bone math)."""
    from greenware.author.bones import local_frame

    local = np.asarray(local_frame(at, toward, parent_length if parent_frame is not None else 0.0), dtype=np.float64)
    return local if parent_frame is None else (np.asarray(parent_frame, dtype=np.float64) @ local)


def bone_toward(parent_frame: np.ndarray, world_dir: Any) -> tuple[float, float, float]:
    """Convert a desired asset-frame direction `world_dir` into the parent bone's local `toward=` vector.

    Because `Asset.bone(..., toward=...)` interprets `toward` in the parent bone's local frame (where +Z runs
    along the parent bone), pass the parent's 4x4 frame from `bone_world_frame(...)` here to aim a child bone
    along any world-space direction cleanly without local-frame confusion.
    """
    d = np.asarray(world_dir, dtype=np.float64).reshape(3)
    norm = float(np.linalg.norm(d))
    if norm <= 1e-12:
        raise ValueError("world_dir must be non-zero")
    d = d / norm
    rot = np.asarray(parent_frame, dtype=np.float64)[:3, :3]
    local = rot.T @ d
    return (float(local[0]), float(local[1]), float(local[2]))
