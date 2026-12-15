"""Terrain in metres, Z up. Shape one surface for both a ground asset and its scene."""
from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import blake2b
import math
from numbers import Integral, Real
from typing import Callable

import numpy as np

from greenware.record.limits import LIMITS

Pair = tuple[float, float]
Triple = tuple[float, float, float]


def _number(label, x, *, positive=False, low=None, high=None):
    if (not isinstance(x, Real) or isinstance(x, bool) or not math.isfinite(x)
            or positive and x <= 0 or low is not None and x < low or high is not None and x > high):
        raise ValueError(f"{label} needs a finite number in range, got {x!r}")
    return float(x)


def _pair(label, xy, *, positive=False):
    x, y = xy
    return _number(label, x, positive=positive), _number(label, y, positive=positive)


def _count(name, value, lowest=1, highest=1_000_000):
    if isinstance(value, bool) or not isinstance(value, Integral) or not lowest <= value <= highest:
        raise ValueError(f"{name} must be an integer from {lowest} to {highest}")
    return int(value)


def _seed(seed, i, j):
    raw = f"{seed},{i},{j}".encode("ascii")
    return (int.from_bytes(blake2b(raw, digest_size=8).digest(), "little") >> 11) / 2**53


def _smooth(t):
    return t * t * (3 - 2 * t)


def noise(x: float, y: float, *, seed: int, spacing: float) -> float:
    """Smooth repeatable noise in [-1, 1]. Spacing is the distance between random samples, in metres."""
    unit = _number("spacing", spacing, positive=True)
    u, v = _number("x", x) / unit, _number("y", y) / unit
    i, j = math.floor(u), math.floor(v)
    a, b = _smooth(u - i), _smooth(v - j)
    seed = _count("seed", seed, -(1 << 63), (1 << 63) - 1)

    def row(k):
        return (1 - a) * _seed(seed, i, k) + a * _seed(seed, i + 1, k)

    return 2 * ((1 - b) * row(j) + b * row(j + 1)) - 1


@dataclass(frozen=True)
class Point:
    at: Triple
    normal: Triple  # geometric surface normal, independent of vertex shading
    slope_deg: float
    depth: float

    @property
    def z(self):
        return self.at[2]


@dataclass(frozen=True)
class Support:
    """Extremes over the whole base of an upright object, including its interior."""
    low: float
    high: float
    slope_deg: float
    depth: float

    @property
    def gap(self):
        return self.high - self.low


@dataclass(frozen=True)
class Pool:
    bounds: tuple[float, float, float, float]
    level: float

    def mesh(self):
        """The bounded water plane. Dry ground above the plane hides it."""
        from greenware.author.kinds import mesh

        x0, y0, x1, y1 = self.bounds
        return mesh([(x0, y0, self.level), (x1, y0, self.level),
                     (x1, y1, self.level), (x0, y1, self.level)],
                    [(0, 1, 2), (0, 2, 3)], uv0=[(0, 0), (1, 0), (1, 1), (0, 1)])


@dataclass(frozen=True)
class Candidate:
    key: str
    at: Triple
    turn: float
    reason: str | None = None


@dataclass(frozen=True)
class Planting:
    accepted: tuple[Candidate, ...]
    rejected: tuple[Candidate, ...]
    missing: int

    def place(self, scene, handle, *, foot: float = 0, params=None):
        """Place every accepted upright copy. Foot is the asset's local ground contact Z."""
        foot = _number("foot", foot)
        for p in self.accepted:
            x, y, z = p.at
            scene.place(handle, at=(x, y, z - foot), turn=p.turn, key=p.key, params=params)


def _axes(turn):
    degrees = _number("turn", turn) % 360.
    if degrees % 90. == 0:
        c, s = ((1., 0.), (0., 1.), (-1., 0.), (0., -1.))[int(degrees // 90) % 4]
    else:
        a = math.radians(degrees)
        c, s = math.cos(a), math.sin(a)
    return np.array([[c, s], [-s, c]])


def _clip(poly, bounds, level=None):
    """Clip a polygon to a rectangle, optionally below a waterline."""
    planes = [(0, bounds[0], 1), (1, bounds[1], 1), (0, bounds[2], -1), (1, bounds[3], -1)]
    if level is not None:
        planes.append((2, level, -1))
    for axis, edge, sign in planes:
        if not len(poly):
            return []
        old = poly[-1]
        d = sign * (old[axis] - edge)
        result = []
        for vertex in poly:
            e = sign * (vertex[axis] - edge)
            if (d < 0) != (e < 0):
                # Start from the same vertex on both sides of a shared edge.
                cross = (old + (vertex - old) * (d / (d - e)) if d >= 0
                         else vertex + (old - vertex) * (e / (e - d)))
                cross[axis] = edge
                result.append(cross)
            if e >= 0:
                result.append(vertex)
            old, d = vertex, e
        poly = result
    return poly


def _slope(normal):
    return math.degrees(math.atan2(math.hypot(*normal[:2]), normal[2]))


def _grid(nx, ny, cell, origin):
    if (nx + 1) * (ny + 1) > LIMITS["mesh_vertices"] or 2 * nx * ny > LIMITS["mesh_triangles"]:
        raise ValueError("ground exceeds one mesh, use fewer cells or separate tiles")
    dx, dy = _pair("cell", (cell, cell) if isinstance(cell, Real) else cell, positive=True)
    x, y = _pair("origin", origin)
    with np.errstate(over="ignore"):
        xs = (x + np.arange(nx + 1) * dx).astype("<f4").astype(float)
        ys = (y + np.arange(ny + 1) * dy).astype("<f4").astype(float)
    for axis in (xs, ys):
        if not np.isfinite(axis).all() or not (np.diff(axis) > 0).all():
            raise ValueError("cell spacing is lost in float32, move the origin closer or use larger cells")
        axis.flags.writeable = False
    return xs, ys


class Ground:
    """Rows run along +X. Successive rows advance along +Y. All surface queries use the GLB's float32 vertices."""

    def __init__(self, heights, *, cell: float | Pair = 1., origin: Pair = (0., 0.)):
        values = np.asarray(heights)
        if values.ndim != 2 or min(values.shape) < 2 or values.dtype.kind not in "fiu":
            raise ValueError("ground needs at least two rows and columns of finite heights")
        ny, nx = values.shape
        self._x, self._y = _grid(nx - 1, ny - 1, cell, origin)
        self._z = self._checked(values)
        self.pools: tuple[Pool, ...] = ()

    @staticmethod
    def _checked(data):
        with np.errstate(over="ignore"):
            result = np.asarray(data, dtype="<f4").astype(float)
        if not np.isfinite(result).all():
            raise ValueError("ground heights must be finite float32 metres")
        result.flags.writeable = False
        return result

    @classmethod
    def from_function(cls, height: Callable[[float, float], float], *, cells: tuple[int, int],
                      cell: float | Pair = 1., origin: Pair = (0., 0.)) -> Ground:
        """Sample a function at every vertex. Queries between vertices follow the triangles."""
        nx, ny = cells
        xs, ys = _grid(_count("cells", nx), _count("cells", ny), cell, origin)
        return cls([[height(float(x), float(y)) for x in xs] for y in ys], cell=cell, origin=origin)

    def _with(self, heights, pools=None):
        ground = object.__new__(Ground)
        ground._x, ground._y = self._x, self._y
        ground._z = self._checked(heights)
        ground.pools = self.pools if pools is None else pools
        return ground

    @property
    def bounds(self):
        return tuple(float(a) for a in (self._x[0], self._y[0], self._x[-1], self._y[-1]))

    def _bounded(self, x, y):
        x0, y0, x1, y1 = self.bounds
        # A decimal edge like 0.1 may sit just outside the stored rectangle.
        # Clamp only if it will be the same point in the game.
        if x < x0 or x > x1:
            x = float(self._checked(x))
        if y < y0 or y > y1:
            y = float(self._checked(y))
        if not (x0 <= x <= x1 and y0 <= y <= y1):
            raise ValueError(f"({x}, {y}) is outside this ground's bounds {self.bounds}")
        return x, y

    def _cell(self, x, y):
        x, y = self._bounded(x, y)
        i = min(int(np.searchsorted(self._x, x, side="right")) - 1, len(self._x) - 2)
        j = min(int(np.searchsorted(self._y, y, side="right")) - 1, len(self._y) - 2)
        return i, j

    def _depth(self, x, y, z):
        return max([0.] + [p.level - z for p in self.pools
                           if p.bounds[0] <= x <= p.bounds[2] and p.bounds[1] <= y <= p.bounds[3]])

    def at(self, x: float, y: float) -> Point:
        """Height, triangle normal, inclination in degrees, and water depth at a point."""
        x, y = self._bounded(*_pair("at", (x, y)))
        i, j = self._cell(x, y)
        dx, dy = self._x[i + 1] - self._x[i], self._y[j + 1] - self._y[j]
        u, v = (x - self._x[i]) / dx, (y - self._y[j]) / dy
        (a, b), (c, d) = self._z[j:j + 2, i:i + 2]
        du, dv = (b - a, d - b) if u >= v else (d - c, c - a)
        z = float(a + du * u + dv * v)
        n = (-du / dx, -dv / dy, 1.)
        length = math.hypot(*n)
        return Point((x, y, z), tuple(float(k / length) for k in n), _slope(n), self._depth(x, y, z))

    def points(self, xy) -> list[Point]:
        return [self.at(x, y) for x, y in xy]

    def route(self, path, *, spacing: float = 1.) -> list[Point]:
        """Walk every triangle crossing and water boundary along a route. Preserve each authored corner."""
        spacing = _number("spacing", spacing, positive=True)
        line = self.points(path)
        if len(line) < 2:
            raise ValueError("a route takes two or more (x, y) points")
        out = line[:1]
        for start, stop in zip(line, line[1:]):
            x, y = start.at[:2]
            dx, dy = stop.at[0] - x, stop.at[1] - y
            count = math.ceil(math.hypot(dx, dy) / spacing)
            if not count:
                continue
            if len(out) + count > 1_000_000:
                raise ValueError("too many route samples, increase spacing")
            events = {0., 1.}
            for axis, (a, step, grid) in enumerate(((x, dx, self._x), (y, dy, self._y))):
                if step:
                    cuts = [p.bounds[k] for p in self.pools for k in (axis, axis + 2)]
                    for edge in (*grid, *cuts):
                        t = float((edge - a) / step)
                        if 0 < t < 1:
                            events.add(t)
            lines = sorted(events)
            for a, b in zip(lines, lines[1:]):
                mid = (a + b) * .5
                i, j = self._cell(x + dx * mid, y + dy * mid)
                w, h = self._x[i + 1] - self._x[i], self._y[j + 1] - self._y[j]
                delta = dx / w - dy / h
                if delta:
                    t = float(((y - self._y[j]) / h - (x - self._x[i]) / w) / delta)
                    if a < t < b:
                        events.add(t)
            if self.pools:
                # Between consecutive events height is affine and the set of pools is constant.
                lines = sorted(events)
                heights = [self.at(x + dx * t, y + dy * t).z for t in lines]
                for a, b, za, zb in zip(lines, lines[1:], heights, heights[1:]):
                    mid = (a + b) * .5
                    for pool in self.pools:
                        x0, y0, x1, y1 = pool.bounds
                        if (x0 <= x + dx * mid <= x1 and y0 <= y + dy * mid <= y1
                                and min(za, zb) < pool.level < max(za, zb)):
                            events.add(a + (b - a) * ((pool.level - za) / (zb - za)))
            events.update(i / count for i in range(1, count))
            if len(out) + len(events) - 1 > 1_000_000:
                raise ValueError("too many route crossings, split the route into shorter sections")
            out.extend(self.at(x + dx * t, y + dy * t) for t in sorted(events) if 0 < t < 1)
            out.append(stop)
        return out

    def support(self, centre: Pair, size: Pair, *, turn: float = 0.) -> Support:
        """Clip the terrain triangles to a rotated footprint. Return the actual range, steepest slope and depth."""
        centre = np.array(_pair("centre", centre))
        hx, hy = np.array(_pair("size", size, positive=True)) / 2
        rotation = _axes(turn)
        corners = np.array([(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]) @ rotation + centre
        start, stop = corners.min(axis=0), corners.max(axis=0)
        a, b = self._cell(*start)
        c, d = self._cell(*stop)
        low, high, slope, depth = math.inf, -math.inf, 0., 0.
        for j in range(b, d + 1):
            for i in range(a, c + 1):
                quad = np.array([(self._x[k], self._y[l], self._z[l, k])
                                 for k, l in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))])
                quad[:, :2] = (quad[:, :2] - centre) @ rotation.T
                for tri in (quad[[0, 1, 2]], quad[[0, 2, 3]]):
                    poly = np.array(_clip(tri, (-hx, -hy, hx, hy)))
                    if len(poly) < 3:
                        continue
                    x, y = poly[:, 0], poly[:, 1]
                    if np.dot(x, np.roll(y, -1)) <= np.dot(y, np.roll(x, -1)):
                        continue
                    low = min(low, float(poly[:, 2].min()))
                    high = max(high, float(poly[:, 2].max()))
                    slope = max(slope, _slope(np.cross(tri[1] - tri[0], tri[2] - tri[0])))
                    if self.pools:
                        poly[:, :2] = poly[:, :2] @ rotation + centre
                        for p in self.pools:
                            wet = _clip(poly, p.bounds)
                            if len(wet):
                                depth = max(depth, p.level - float(min(v[2] for v in wet)))
        if not math.isfinite(low):
            raise ValueError("the footprint is too small to resolve on this ground")
        return Support(low, high, slope, depth)

    def place(self, scene, handle, *, at: Pair, footprint: Pair | None = None, turn: float = 0., foot: float = 0.,
              clearance: float = 0., max_gap: float | None = None, max_slope: float = 90., dry: bool = True,
              key: str | None = None, params=None) -> Support:
        """Place an upright object with its local foot at least clearance metres above its highest support."""
        at = tuple(map(float, self._checked(_pair("at", at))))
        p = self.at(*at)
        base = (self.support(at, footprint, turn=turn) if footprint is not None
                else Support(p.z, p.z, p.slope_deg, p.depth))
        if max_gap is not None and base.gap > _number("max_gap", max_gap, low=0):
            raise ValueError(f"ground gap {base.gap:.5g} m exceeds {max_gap} m, grade a pad or move the footprint")
        if base.slope_deg > _number("max_slope", max_slope, low=0, high=90):
            raise ValueError(f"ground slope {base.slope_deg:.4g} degrees exceeds {max_slope}, try a flatter place")
        if dry and base.depth > 0:
            raise ValueError(f"water up to {base.depth:.4g} m deep under this footprint, move it or use dry=False")
        z = base.high - _number("foot", foot) + _number("clearance", clearance, low=0)
        scene.place(handle, at=(*p.at[:2], z), turn=turn, key=key, params=params)
        return base

    def pool(self, bounds, *, level: float) -> Ground:
        """Add one bounded water surface, (min X, min Y, max X, max Y), in this terrain's frame."""
        x0, y0, x1, y1 = map(float, self._checked(bounds))
        z = float(self._checked(_number("level", level)))
        self._cell(x0, y0)
        self._cell(x1, y1)
        if x0 >= x1 or y0 >= y1:
            raise ValueError("pool bounds must have positive width and length")
        return self._with(self._z, self.pools + (Pool((x0, y0, x1, y1), z),))

    def _graded(self, distance, height, shoulder):
        width = _number("shoulder", shoulder, low=0)
        t = _smooth(np.clip(distance / width, 0., 1.)) if width else (distance > 0).astype(float)
        return self._with(height * (1. - t) + self._z * t)

    def pad(self, centre: Pair, size: Pair, *, height: float | None = None, turn: float = 0.,
            shoulder: float = 1.) -> Ground:
        """Grade a flat pad. Level the vertices of every cell meeting the footprint, then blend the edges."""
        cx, cy = _pair("centre", centre)
        sx, sy = _pair("size", size, positive=True)
        z = self.at(cx, cy).z if height is None else _number("height", height)
        r = _axes(turn)
        for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            self._cell(*(np.array([a * sx / 2, b * sy / 2]) @ r + [cx, cy]))
        x, y = self._x - cx, self._y[:, None] - cy
        px = np.abs(x * r[0, 0] + y * r[0, 1]) - sx / 2
        py = np.abs(x * r[1, 0] + y * r[1, 1]) - sy / 2
        # Any vertex of a touched triangle is at most a cell diagonal outside the base.
        margin = math.hypot(np.diff(self._x).max(), np.diff(self._y).max())
        return self._graded(np.hypot(np.maximum(px, 0.), np.maximum(py, 0.)) - margin, z, shoulder)

    def trail(self, path, *, width: float, shoulder: float = 1.) -> Ground:
        """Grade a path of (x, y, height) stations by nearest segment. Use cells finer than its width."""
        points = [tuple(_number("trail", n) for n in v) for v in path]
        if len(points) < 2 or any(len(v) != 3 for v in points):
            raise ValueError("trail needs at least two (x, y, height) stations")
        half = _number("width", width, positive=True) / 2
        for p in points:
            self._cell(*p[:2])
        gap = np.full_like(self._z, np.inf)
        height = self._z.copy()
        for start, stop in zip(points, points[1:]):
            dx, dy, dz = np.subtract(stop, start)
            if dx == 0 and dy == 0:
                raise ValueError("consecutive trail stations must be apart in XY")
            x, y = self._x - start[0], self._y[:, None] - start[1]
            t = np.clip((x * dx + y * dy) / (dx * dx + dy * dy), 0., 1.)
            distance = np.hypot(x - t * dx, y - t * dy)
            height = np.where(distance < gap, start[2] + t * dz, height)
            gap = np.minimum(gap, distance)
        return self._graded(gap - half, height, shoulder)

    def scatter(self, count: int, *, seed: int, prefix: str, spacing: float = 1., max_slope: float = 90.,
                attempts: int | None = None, exclude=(), dry: bool = True,
                allow: Callable[[Point], bool] | None = None) -> Planting:
        """Try stable keyed candidates. Each exclusion is a disc (x, y, radius). All rejections remain visible."""
        import re

        count = _count("count", count, 0, LIMITS["scene_placements"])
        seed = _count("seed", seed, -(1 << 63), (1 << 63) - 1)
        spacing = _number("spacing", spacing, positive=True)
        slope = _number("max_slope", max_slope, low=0, high=90)
        if not isinstance(prefix, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,55}", prefix):
            raise ValueError("prefix takes a short name beginning with a letter, up to 56 characters")
        holes = [(*_pair("exclude", (x, y)), _number("radius", r, low=0)) for x, y, r in exclude]
        limit = _count("attempts", attempts, 0) if attempts is not None else count * 20
        x0, y0, x1, y1 = self.bounds
        buckets = {}
        kept, refused = [], []
        for i in range(limit):
            if len(kept) == count:
                break
            x = float(np.float32(x0 + (x1 - x0) * _seed(seed, i, 0)))
            y = float(np.float32(y0 + (y1 - y0) * _seed(seed, i, 1)))
            p = self.at(x, y)
            candidate = Candidate(f"{prefix}_{i}", p.at, 360 * _seed(seed, i, 2))
            a, b = math.floor((x - x0) / spacing), math.floor((y - y0) / spacing)
            reason = None
            if p.depth > 0 and dry:
                reason = "water"
            elif p.slope_deg > slope:
                reason = "slope"
            elif any(math.hypot(x - cx, y - cy) < r for cx, cy, r in holes):
                reason = "excluded"
            elif allow is not None and not allow(p):
                reason = "filter"
            elif any(math.hypot(x - q[0], y - q[1]) < spacing
                     for k in range(a - 1, a + 2) for l in range(b - 1, b + 2) for q in buckets.get((k, l), ())):
                reason = "spacing"
            if reason:
                refused.append(replace(candidate, reason=reason))
            else:
                buckets.setdefault((a, b), []).append(p.at)
                kept.append(candidate)
        return Planting(tuple(kept), tuple(refused), count - len(kept))

    def water_mesh(self, index: int = 0, *, tile: float = 1., color: Callable[[float], tuple] | None = None):
        """The wet part of a pool, trimmed to the shore. The optional colour function receives depth in metres."""
        from greenware.author.kinds import mesh

        tile = _number("tile", tile, positive=True)
        if isinstance(index, bool) or not isinstance(index, Integral) or not 0 <= index < len(self.pools):
            raise ValueError("choose a pool on this ground by its zero-based index")
        pool = self.pools[index]
        a, b = self._cell(*pool.bounds[:2])
        c, d = self._cell(*pool.bounds[2:])
        lookup, positions, faces, colors = {}, [], [], []

        def vertex(v):
            xy = tuple(map(float, np.float32(v[:2])))
            if xy not in lookup:
                lookup[xy] = len(positions)
                positions.append((*xy, pool.level))
                if color is not None:
                    colors.append(color(max(0., pool.level - float(v[2]))))
            return lookup[xy]

        for j in range(b, d + 1):
            for i in range(a, c + 1):
                if self._z[j:j+2, i:i+2].min() >= pool.level:
                    continue
                quad = np.array([(self._x[k], self._y[l], self._z[l, k])
                                 for k, l in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))])
                for tri in (quad[[0, 1, 2]], quad[[0, 2, 3]]):
                    poly = _clip(tri, pool.bounds, pool.level)
                    if len(poly) < 3 or all(p[2] >= pool.level for p in poly):
                        continue
                    for k in range(1, len(poly) - 1):
                        fan = [poly[0], poly[k], poly[k + 1]]
                        xy = np.asarray(fan, np.float32)[:, :2].astype(float)
                        u, v = xy[1:] - xy[0]
                        if u[0]*v[1] > u[1]*v[0]:
                            faces.append(tuple(vertex(p) for p in fan))
        if not faces:
            raise ValueError("this pool is dry, raise the level or move the bounds over lower ground")
        uv = (np.array(positions)[:, :2] - pool.bounds[:2]) / tile
        return mesh(positions, faces, uv0=uv, colors=colors or None)

    def skirt(self, *, bottom: float):
        """Vertical sides following the ground boundary, for a cutaway view. The bottom stays open."""
        from greenware.author.kinds import mesh

        z = float(self._checked(_number("bottom", bottom)))
        positions, faces = [], []
        nx, ny = len(self._x), len(self._y)
        edges = ([(i, 0) for i in range(nx)], [(nx-1, j) for j in range(ny)],
                 [(i, ny-1) for i in reversed(range(nx))], [(0, j) for j in reversed(range(ny))])
        for edge in edges:
            for k, (i, j) in enumerate(edge):
                x, y, h = self._x[i], self._y[j], self._z[j, i]
                if z >= h:
                    raise ValueError("bottom must lie below every boundary vertex")
                n = len(positions)
                positions.extend([(x, y, z), (x, y, h)])
                if k:
                    faces.extend([(n-2, n, n+1), (n-2, n+1, n-1)])
        return mesh(positions, faces)

    def mesh(self, *, tile: float = 1., color: Callable[[Point], tuple] | None = None):
        """An indexed ground mesh with UV0 in tile-sized metres, ready for Asset.part()."""
        from greenware.author.kinds import mesh

        tile = _number("tile", tile, positive=True)
        x, y = np.meshgrid(self._x, self._y)
        positions = np.column_stack((x.ravel(), y.ravel(), self._z.ravel()))
        uv = (positions[:, :2] - positions[0, :2]) / tile
        ids = np.arange(x.size).reshape(x.shape)
        a, b, c, d = (part.ravel() for part in (ids[:-1, :-1], ids[:-1, 1:], ids[1:, :-1], ids[1:, 1:]))
        faces = np.column_stack((a, b, d, a, d, c)).reshape(-1, 3)
        colors = [color(self.at(x, y)) for x, y, _ in positions] if color is not None else None
        return mesh(positions, faces, uv0=uv, colors=colors)
