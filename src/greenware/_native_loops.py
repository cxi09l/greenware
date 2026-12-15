"""Reference and native boundaries for the measured geometry loops."""
from __future__ import annotations

import numpy as np


def grid_counts(*args):
    from greenware.measure.raster import _row_counts_python
    return _row_counts_python(*args)


def can_grid_counts(tri, x0, nx, hx, y0, ny, hy):
    return (type(tri) is np.ndarray and tri.ndim == 3 and tri.shape[1:] == (3, 2)
            and tri.dtype == np.float64 and tri.flags.c_contiguous and tri.flags.aligned
            and len(tri) <= 1 << 20 and type(nx) is int and 0 < nx <= 1 << 30
            and type(ny) is int and 0 < ny <= 1 << 18
            and all(type(v) in (float, int, np.float64) and abs(v) <= 1.e8 for v in (x0, hx, y0, hy))
            and min(hx, hy) >= 1.e-8)


def native_grid_counts(function, tri, x0, nx, hx, y0, ny, hy):
    counts = np.empty(ny, dtype=np.int64)
    if function(tri, x0, nx, hx, y0, ny, hy, counts):
        return counts
    return None


def triangulate_cap(poly: np.ndarray) -> np.ndarray:
    """Triangles of a simple counter-clockwise polygon, by ear clipping."""
    idx = list(range(len(poly)))
    out = []

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    guard = 0
    while len(idx) > 3 and guard < 10 * len(poly):
        guard += 1
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = poly[i0], poly[i1], poly[i2]
            if cross(a, b, c) <= 1e-15:
                continue
            if any(cross(a, b, poly[j]) >= 0 and cross(b, c, poly[j]) >= 0 and cross(c, a, poly[j]) >= 0
                   for j in idx if j not in (i0, i1, i2)):
                continue
            out.append((i0, i1, i2))
            del idx[k]
            break
        else:
            raise ValueError("the outline crosses itself")
    out.append(tuple(idx))
    return np.array(out, dtype=np.int64)


def can_triangulate_cap(poly: np.ndarray) -> bool:
    return (
        type(poly) is np.ndarray
        and poly.ndim == 2 and poly.shape[1] == 2 and len(poly) >= 4
        and poly.dtype == np.float64 and poly.flags.c_contiguous and poly.flags.aligned
        and np.geterr()["under"] == "ignore"
    )


def native_triangulate_cap(function, poly: np.ndarray) -> np.ndarray | None:
    out = np.empty((len(poly) - 2, 3), dtype=np.int64)
    if function(poly, out) != 0:
        # Let the reference issue the original exception and floating point warnings.
        return None
    return out


def flush_candidate_pairs(boxes, tolerance: float) -> np.ndarray:
    """Keep sorted box indices in original sweep order."""
    return np.array(list(iter_flush_candidate_pairs(boxes, tolerance)), dtype=np.intp).reshape(-1, 2)


def iter_flush_candidate_pairs(boxes, tolerance: float):
    for a, (_, lo_a, hi_a) in enumerate(boxes):
        for b in range(a + 1, len(boxes)):
            _, lo_b, hi_b = boxes[b]
            if lo_b[0] > hi_a[0] + tolerance:
                break
            if (lo_b[1] > hi_a[1] + tolerance or lo_a[1] > hi_b[1] + tolerance
                    or lo_b[2] > hi_a[2] + tolerance or lo_a[2] > hi_b[2] + tolerance):
                continue
            yield a, b


def can_flush_candidate_pairs(boxes, tolerance: float) -> bool:
    # Surface bounds are float64. Use the original sweep for tiny or large batches,
    # where respectively conversion overhead and storing every pair dominate.
    return (type(boxes) in (list, tuple) and 2 <= len(boxes) <= MAX_FLUSH_BATCH
            and type(tolerance) in (float, np.float64) and 0 <= tolerance <= 1)


MAX_FLUSH_BATCH = 512


def native_flush_candidate_pairs(function, boxes, tolerance: float) -> np.ndarray | None:
    rows = []
    for box in boxes:
        if type(box) not in (tuple, list) or len(box) != 3:
            return None
        _, lo, hi = box
        if (type(lo) is not np.ndarray or type(hi) is not np.ndarray
                or lo.shape != (3,) or hi.shape != (3,) or lo.dtype != np.float64 or hi.dtype != np.float64):
            return None
        rows.append((lo, hi))
    bounds = np.asarray(rows)
    pairs = function(np.ascontiguousarray(bounds).reshape(-1, 6), tolerance)
    return np.array(pairs, dtype=np.intp).reshape(-1, 2)


def meshopt_order(before, candidate):
    """Choose a triangle order and pack its first-use vertex table. Model a 16-entry LRU."""
    from collections import Counter

    def cost(items):
        hits, cache = 0, []
        for vertex in items:
            if vertex in cache:
                cache.remove(vertex)
                hits += 1
            elif len(cache) == 16:
                cache.pop()
            cache.insert(0, vertex)
        return len(items) - hits

    if (before.ndim != 2 or before.shape[1:] != (3,) or before.shape != candidate.shape
            or Counter(map(tuple, before)) != Counter(map(tuple, candidate))):
        raise ValueError("expected a permutation of oriented triangles")
    left, right = before.ravel().tolist(), candidate.ravel().tolist()
    plain, improved = cost(left), cost(right)
    stream = right if improved <= plain else left
    remap = {}
    indices = [remap.setdefault(vertex, len(remap)) for vertex in stream]
    return np.array([plain, improved, len(remap), *remap, *indices], dtype=np.uint32)


def can_meshopt_order(*arrays):
    return all(isinstance(a, np.ndarray) and a.dtype == np.uint32 and a.ndim == 2 and a.shape[1] == 3
               and a.flags.c_contiguous and a.flags.aligned for a in arrays)


def native_meshopt_order(function, before, candidate):
    try:
        packed = function(before, candidate)
    except ValueError as exc:
        if str(exc) != "expected a permutation of oriented triangles":
            raise
        return None  # let the reference implementation issue its ordinary input refusal
    return np.asarray(packed, dtype=np.uint32)


def meshopt_run(node, request, env):
    """Portable twin of the compiled meshoptimizer driver. Execute only the packaged script."""
    from pathlib import Path
    import subprocess

    driver = (Path(__file__).parent / "levels" / "meshopt.mjs").read_text(encoding="utf8")
    proc = subprocess.run([node, "--input-type=module", "--eval", driver], input=request, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=90,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return np.frombuffer(proc.stdout if not proc.returncode else b"", dtype=np.uint8)


def native_meshopt_run(function, node, request, env):
    return np.frombuffer(function(node, request, env), dtype=np.uint8)


def meshopt_case():
    from greenware.levels.meshopt import _pack, _runtime

    return _runtime([{"indices": _pack([2, 0, 1, 1, 0, 3], "<u4"), "target": 6}])
