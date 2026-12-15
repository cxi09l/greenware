"""Pack periodic UV charts into strips without cutting triangles or resampling maps."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import gcd, lcm
from numbers import Integral
from typing import Any

import numpy as np

from greenware.errors import Fault, GreenwareError
from greenware.record.limits import LIMITS


@dataclass(frozen=True)
class StripPatch:
    """One indexed UV chart or group of charts. Optional geometry guides seam placement."""

    source: str
    uv0: Any
    indices: Any
    positions: Any = None
    normals: Any = None


@dataclass(frozen=True)
class StripMesh:
    """Gather each original vertex channel with source_vertices. Use indices and uv0 as given."""

    source_vertices: np.ndarray
    indices: np.ndarray
    uv0: np.ndarray


@dataclass(frozen=True)
class StripRegion:
    """In pixels along the packed axis. start and span exclude padding."""

    period: tuple[int, int]
    start: int
    span: int
    phase: int
    safe_mip: int


@dataclass(frozen=True)
class StripLayout:
    """Atlas dimensions in (width, height) order and the remapped vertex rows of every patch."""

    size: tuple[int, int]
    axis: str
    padding: int
    regions: dict[str, StripRegion]
    patches: dict[str, StripMesh]

    @property
    def safe_mip(self) -> int:
        """Highest level with isolated bilinear footprints for aligned 2x2 box downsampling."""
        return min(r.safe_mip for r in self.regions.values())

    def paint(self, images: Mapping[str, Any]) -> np.ndarray:
        """Copy one channel set, including true periodic padding. No rotation or color conversion."""
        if not isinstance(images, Mapping) or set(images) != set(self.regions):
            raise ValueError("Supply exactly one image for each strip source.")
        out = None
        along = int(self.axis == "v")
        across = np.arange(self.size[1-along])
        for name, r in self.regions.items():
            a = np.asarray(images[name])
            if (a.dtype != np.uint8 or a.ndim not in (2, 3) or a.shape[:2] != r.period[::-1]
                    or (a.ndim == 3 and not 1 <= a.shape[2] <= 4)):
                raise ValueError(f"Image {name!r} needs uint8 pixels at {r.period}, with one to four channels.")
            if out is None:
                out = np.empty((*self.size[::-1], *a.shape[2:]), np.uint8)
            elif out.shape[2:] != a.shape[2:]:
                raise ValueError("Use the same channel layout for all images in one paint call.")
            lo, hi = r.start - self.padding, r.start + r.span + self.padding
            strip = np.arange(lo, hi) + (r.phase - r.start)
            x, y = (strip, across) if along == 0 else (across, strip)
            dest = out[:, lo:hi] if along == 0 else out[lo:hi]
            dest[:] = a[(y % a.shape[0])[:, None], x % a.shape[1]]
        return out


def _pixels(value, name, minimum=1):
    if (isinstance(value, bool) or not isinstance(value, Integral)
            or not minimum <= value <= LIMITS["texture_dim"]):
        raise ValueError(f"{name} must be a whole number of pixels from {minimum} to {LIMITS['texture_dim']}.")
    return int(value)


def _matrix(name, values, columns, rows=None):
    a = np.asarray(values)
    if (a.dtype.kind not in "fiu" or a.ndim != 2 or a.shape[1] != columns
            or not len(a) or (rows is not None and len(a) != rows)):
        raise ValueError(f"{name} needs a nonempty array with {columns} columns and one row per vertex.")
    with np.errstate(over="ignore"):
        a = a.astype(np.float32).astype(np.float64)
    if not np.isfinite(a).all():
        raise ValueError(f"{name} must be finite at mesh precision.")
    return a


def _patch(name, p, tangent):
    if not isinstance(p, StripPatch) or not isinstance(p.source, str):
        raise ValueError(f"Use StripPatch with a source name for {name!r}.")
    uv = _matrix(f"{name}.uv0", p.uv0, 2)
    f = np.asarray(p.indices)
    if (f.dtype.kind not in "iu" or f.ndim != 2 or f.shape[1] != 3 or not len(f)
            or f.min() < 0 or f.max() >= len(uv)):
        raise ValueError(f"{name}.indices must be a nonempty array of in-range triangle index triples.")
    if not isinstance(p.indices, np.ndarray):
        # NumPy promotes a mixed list like [[False, 2, 3]] to integers.
        if any(isinstance(i, (bool, np.bool_)) for i in np.asarray(p.indices, dtype=object).flat):
            raise ValueError(f"{name}.indices cannot contain booleans.")
    if len(uv) > LIMITS["mesh_vertices"] or len(f) > LIMITS["mesh_triangles"]:
        raise ValueError(f"{name} exceeds the mesh size limits. Split the input into smaller patches.")
    xyz, normals = None, None
    if tangent and p.positions is None:
        raise ValueError(f"Supply {name}.positions for tangent seam selection.")
    if p.positions is not None:
        xyz = _matrix(f"{name}.positions", p.positions, 3, len(uv))
    if p.normals is not None:
        normals = _matrix(f"{name}.normals", p.normals, 3, len(uv))
        size = np.linalg.norm(normals, axis=1, keepdims=True)
        if np.any(size == 0):
            raise ValueError(f"{name}.normals must have nonzero length.")
        normals /= size
    return StripPatch(p.source, uv, f.astype(np.int64), xyz, normals)


def _incidence(batch, tangent):
    """One cost per incident vertex. Keep reflected tangent charts independent."""
    rows, weights = [], []
    offset = 0
    for p in batch:
        f = p.indices
        if tangent:
            a, b, c = p.positions[f].transpose(1, 0, 2)
            u, v, w = p.uv0[f].transpose(1, 0, 2)
            d, e = v-u, w-u
            sign = np.sign(d[:, 0]*e[:, 1] - d[:, 1]*e[:, 0])
            along = ((b-a)*e[:, 1:] - (c-a)*d[:, 1:]) * sign[:, None]
            ids = np.unique(2*f + (sign[:, None] < 0), return_inverse=True)[1].ravel()
            unit = np.repeat(along, 3, axis=0)
            if p.normals is not None:
                n = p.normals[f.ravel()]
                unit -= n * np.sum(n*unit, axis=1, keepdims=True)
            unit /= np.maximum(np.linalg.norm(unit, axis=1, keepdims=True), 1e-30)
            count = np.bincount(ids)
            total = np.zeros((len(count), 3))
            np.add.at(total, ids, unit)
            # Penalize seams between unlike tangent directions. About three
            # degrees of local deviation doubles the cost of a planar cut.
            spread = 1 - np.clip(np.linalg.norm(total, axis=1)/count, 0, 1)
            cost = 1 + np.rint(740*spread).astype(np.int32)
        else:
            ids = f.ravel()
            cost = np.ones(len(p.uv0), np.int32)
        weights.append(cost)
        rows.append(ids+offset)
        offset += len(cost)
    return np.concatenate(rows), np.concatenate(weights)


def _range(rows, n, low, high):
    lo = np.full(n, 2**60, dtype=np.int64)
    hi = np.full(n, -(2**60), dtype=np.int64)
    np.minimum.at(lo, rows, low)
    np.maximum.at(hi, rows, high)
    return lo, hi


def _cut(rows, cost, lower, upper, solver):
    """Minimum vertex cost for a strip narrower than two repeats.

    Each vertex then admits at most two integer shifts. A free face chooses
    between the same two shifts at each incident vertex. A mixed set of faces
    pays for the vertex once, regardless of how many triangles share it.
    """
    lo, hi = lower.repeat(3), upper.repeat(3)
    low, high = _range(rows, len(cost), lo, hi)
    active = high > low
    if not np.any(active):
        return lower, 0
    csr_matrix, maximum_flow, breadth_first_order = solver
    use = active[rows]
    vertex = np.cumsum(active)[rows[use]]-1
    free = upper > lower
    n = int(free.sum())
    face = np.cumsum(free)[np.flatnonzero(use)//3]+1
    # Source (0) means larger shift. Sink (1) means smaller shift.
    fixed = np.where(lo[use] == high[rows[use]], 0, 1)
    face = np.where(lo[use] == hi[use], fixed, face)
    left = n+2+np.arange(int(active.sum()))
    right = left+len(left)
    count = int(right[-1]+1)
    # Deduplicate arcs involving fixed faces before assigning large capacities.
    arcs = np.unique(face.astype(np.int64)*count+vertex)
    face, vertex = arcs//count, arcs%count
    starts = np.r_[face, right[vertex], left]
    ends = np.r_[left[vertex], face, right]
    cap = cost[active]
    hard = int(cap.sum())+1
    if hard > 2**30:
        raise ValueError("Tangent seam graph too large. Pack fewer patches or use seam='compact'.")
    data = np.r_[np.full(2*len(face), hard, np.int32), cap]
    graph = csr_matrix((data, (starts, ends)), shape=(count, count))
    cut = maximum_flow(graph, 0, 1)
    residual = graph-cut.flow
    residual.eliminate_zeros()
    group = breadth_first_order(residual, 0, directed=True, return_predecessors=False)
    chosen = np.zeros(n+2, bool)
    chosen[group[group < n+2]] = True
    turns = lower.copy()
    turns[free] += chosen[2:]
    return turns, int(cut.flow_value)


def _place(batch, along, period, padding, alignment, extra, solver):
    """Find the smallest aligned strip covering every triangle without wrapping its corners."""
    grid = gcd(period, padding, alignment)
    n = period // grid
    coords = np.concatenate([p.uv0[:, along][p.indices] for p in batch]) * n
    # Stay inside the exact integer range before converting to int64.
    if np.max(np.abs(coords)) > 2**52:
        raise ValueError("UV coordinates are too large to retain pixel precision. Recenter the charts.")
    lo = np.floor(coords.min(axis=1)).astype(np.int64)
    hi = np.ceil(coords.max(axis=1)).astype(np.int64)
    # At phase p, a triangle with low residue r < p wraps by one period.
    # Suffix and prefix maxima give all possible right edges in O(faces + n).
    r = lo % n
    peak = np.full(n, -(2**60), np.int64)
    np.maximum.at(peak, r, r+hi-lo)
    suffix = np.maximum.accumulate(peak[::-1])[::-1]
    prefix = np.r_[-(2**60), np.maximum.accumulate(peak[:-1])+n]
    # A constant swatch at an integer texel edge needs only its two gutters.
    width = np.maximum(0, np.maximum(suffix, prefix)-np.arange(n))
    required = int(width.min())*grid + 2*padding + extra
    size = ((required + alignment-1)//alignment)*alignment
    if size > LIMITS["texture_dim"]:
        raise Fault(f"The chart from {batch[0].source!r} does not fit. It needs {size} pixels.",
                    "Try the other axis, use less padding or split triangles spanning many repeats.")
    span = (size-2*padding)//grid
    phases = np.flatnonzero(width <= span)
    # Bound the cost of seam selection independently of the texture dimensions.
    if len(phases) > 32:
        phases = phases[np.linspace(0, len(phases)-1, 32, dtype=int)]
    rows, cost = _incidence(batch, solver is not None)
    best = None
    for phase in phases:
        lower = -((phase+span-hi)//n)
        upper = (lo-phase)//n
        if solver is not None and span < 2*n:
            turns, cuts = _cut(rows, cost, lower, upper, solver)
        else:
            turns = np.clip(0, lower, upper)
            ids = turns.repeat(3)
            left, right = _range(rows, len(cost), ids, ids)
            cuts = int(cost[left < right].sum())
        score = (cuts, np.count_nonzero(turns), int(phase))
        if best is None or score < best[0]:
            best = (score, int(phase)*grid, turns)
    return size, best[1], best[2]


def _winding(uv):
    a, b, c = uv.transpose(1, 0, 2)
    x, y = b-a, c-a
    return np.sign(x[:, 0]*y[:, 1] - x[:, 1]*y[:, 0])


def _remap(name, p, region, turns, along, size):
    f = p.indices
    corners = np.column_stack((f.ravel(), turns.repeat(3)))
    unique, inverse = np.unique(corners, axis=0, return_inverse=True)
    ids, offsets = unique.T
    if len(ids) > LIMITS["mesh_vertices"]:
        raise ValueError(f"Strip cuts exceed the vertex limit for {name!r}. Split the input patch.")
    faces = inverse.reshape(-1, 3).astype(np.uint32)
    pixels = p.uv0[ids]*region.period
    pixels[:, along] = ((p.uv0[ids, along]-offsets)*region.period[along]
                        + region.start-region.phase)
    uv = (pixels/size).astype(np.float32)
    restored = uv.astype(np.float64)
    if (np.max(np.abs(restored*size-pixels)) > 1/1024
            or not np.array_equal(_winding(p.uv0[f]), _winding(restored[faces]))):
        raise Fault(f"Packing {name!r} loses UV precision or changes triangle orientation at float32.",
                    "Recenter large UV offsets, repair narrow UV triangles or use a separate material.")
    return StripMesh(ids.copy(), faces, uv)


def _mip(start, width, extent, padding):
    # An aligned edge is shared by box cells through this level. Bilinear
    # sampling stays inside if every query lies half a cell or farther in.
    level = 0
    block = 2
    while block <= 2*padding and not (start % block or width % block or extent % block):
        level += 1
        block *= 2
    return level


def pack_strips(patches: Mapping[str, StripPatch], periods: Mapping[str, tuple[int, int]], *,
                axis: str = "u", padding: int = 32, alignment: int = 32,
                extra: Mapping[str, int] | None = None, max_size: int = 4096,
                seam: str = "compact") -> StripLayout:
    """Pack repeating maps. Supply source sizes as (width, height) in pixels.

    Each triangle moves by whole repeats along the chosen axis. The other axis
    repeats natively over the least common multiple of source periods. Regions
    follow periods' insertion order. alignment rounds outer strip widths,
    padding supplies matching neighbors on each side, and extra optionally
    reserves more pixels by source name to make room for fewer cuts.

    The default seam policy uses NumPy. 'tangent' needs positions and the
    optional SciPy runner for a curvature-weighted cut on narrow strips.
    See docs/atlas-strips.md for precision, mip and material constraints.
    """
    if axis not in ("u", "v") or seam not in ("compact", "tangent"):
        raise ValueError("Choose axis='u' or 'v' and seam='compact' or 'tangent'.")
    along = int(axis == "v")
    padding = _pixels(padding, "padding")
    alignment = _pixels(alignment, "alignment")
    max_size = _pixels(max_size, "max_size")
    if alignment & (alignment-1):
        raise ValueError("alignment must be a power of two.")
    if not isinstance(periods, Mapping) or not periods or not isinstance(patches, Mapping) or not patches:
        raise ValueError("Provide nonempty mappings of named periods and patches.")
    extra = {} if extra is None else extra
    if not isinstance(extra, Mapping) or not set(extra).issubset(periods):
        raise ValueError("Use source names from periods for extra pixels.")
    sizes, groups = {}, {}
    across = 1
    for name, dims in periods.items():
        if (not isinstance(name, str) or not name or not isinstance(dims, (list, tuple))
                or len(dims) != 2):
            raise ValueError("Use named (width, height) source periods.")
        size = tuple(_pixels(x, name) for x in dims)
        across = lcm(across, size[1-along])
        if across > max_size:
            raise Fault(f"The common transverse period of {across} pixels exceeds max_size.",
                        "Use source sizes with compatible repeats or try the other axis.")
        sizes[name] = size
        groups[name] = {}
    tangent = seam == "tangent"
    solver = None
    if tangent:
        try:
            from scipy.sparse import csr_matrix
            from scipy.sparse.csgraph import breadth_first_order, maximum_flow
        except ImportError:
            raise GreenwareError("MISSING_PACKAGE", "Tangent strip selection needs SciPy.",
                                 "Use seam='compact' or install the optional runner extra.") from None
        solver = csr_matrix, maximum_flow, breadth_first_order
    for name, item in patches.items():
        if not isinstance(name, str) or not name:
            raise ValueError("Give each patch a nonempty name.")
        p = _patch(name, item, tangent)
        if p.source not in sizes:
            raise ValueError(f"No period supplied for {p.source!r}.")
        groups[p.source][name] = p
    cursor = 0
    runs = {}
    for source, group in groups.items():
        if not group:
            raise ValueError(f"No patch supplied for {source!r}.")
        width, phase, turns = _place(list(group.values()), along, sizes[source][along], padding,
                                     alignment, _pixels(extra.get(source, 0), "extra", 0), solver)
        if cursor+width > max_size:
            raise Fault(f"The strips do not fit max_size. Through {source!r} they need {cursor+width} pixels.",
                        "Pack fewer sources per material, reduce padding or try the other axis.")
        runs[source] = cursor, width, phase, turns
        cursor += width
    size = (cursor, across) if along == 0 else (across, cursor)
    regions, meshes = {}, {}
    for source, (start, width, phase, turns) in runs.items():
        r = StripRegion(sizes[source], start+padding, width-2*padding, phase,
                        _mip(start, width, cursor, padding))
        regions[source] = r
        offset = 0
        for name, p in groups[source].items():
            stop = offset+len(p.indices)
            meshes[name] = _remap(name, p, r, turns[offset:stop], along, size)
            offset = stop
    return StripLayout(size, axis, padding, regions, meshes)
