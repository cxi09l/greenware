"""Reduce a convex hull to the corners an engine can hold, and say how far it grew (M1-42).

The reduced shape encloses every point given, so its corners are new points, at or beyond the true hull's, stored
to the micrometre. It is made in two steps:
1. A start shape: the true hull, when it has at most START corners. A bigger hull is first wrapped by planes: a
   box around it is cut, again and again, by the plane that touches the true hull nearest to the corner that
   stands out furthest, until it has START_WRAPPED corners.
2. Two neighbouring corners at a time become one, outside every face of both, the pair that grows the shape least
   first, until the limit is met. Corners nearer than NEAR become one, before and after.
The planes alone, stopped at the limit, are kept when they happen to stand out less.

The same corners everywhere: step 2's shape is in whole micrometres and its tests are in whole numbers, so what
encloses what has no rounding at all. Choosing uses only + - * / and square roots, which every machine rounds the
same way (no sine, no matrix library, no sum() of floats, which Python 3.12 changed), and ties go to the smaller
coordinates. What is left to trust is the list of true corners, which comes from Manifold, as an unreduced hull's
does.
"""
from __future__ import annotations

import heapq
import itertools
import math

import numpy as np

# A hull of at most START corners is merged as it is. A bigger one is first wrapped in planes making START_WRAPPED
# corners, which is quicker but grows more: an egg of 600 corners grew 12.4 mm for each 0.9 m merged as it is, and
# 15.5 wrapped. A hull takes 1 to 3 seconds (10 December 2026), a cone of 500 sides 4.
START = 600
START_WRAPPED = 400
CROWDED = 20  # planes around a pair of corners past which the pair is left alone, as it costs more than it saves
NEAR = 1e-4  # corners nearer than this share of the hull's longest side become one, so engines get no slivers
MARGIN_UM = 3  # each face starts this far out, so rounding a corner to the micrometre cannot uncover a point


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(v):
    length = math.sqrt(float(_dot(v, v)))
    return (v[0] / length, v[1] / length, v[2] / length)


class Points:
    """A cloud of points, as the convex shape around them."""

    def __init__(self, pts: np.ndarray):
        self.x, self.y, self.z = (np.ascontiguousarray(pts[:, k], dtype=np.float64) for k in range(3))
        self.rows = [(float(x), float(y), float(z)) for x, y, z in pts]

    def furthest(self, n) -> tuple[int, float]:
        """The point furthest along n, and how far."""
        reach = self.x * n[0] + self.y * n[1] + self.z * n[2]
        i = int(np.argmax(reach))
        return i, float(reach[i])

    def out(self, p) -> tuple[tuple, float]:
        """From the nearest point of the shape to p: the way, and how far (nothing for a p inside)."""
        simplex, ids = [_sub(self.rows[0], p)], [0]
        near = simplex[0]
        for _ in range(500):
            square = _dot(near, near)
            if square < 1e-24:
                return (0.0, 0.0, 0.0), 0.0
            i, _ = self.furthest((-near[0], -near[1], -near[2]))
            q = _sub(self.rows[i], p)
            if i in ids or square - _dot(near, q) <= 1e-12 * square:
                break
            found, keep = _nearest(simplex + [q])
            if _dot(found, found) >= square:
                break
            near, ids = found, [(ids + [i])[k] for k in keep]
            simplex = [(simplex + [q])[k] for k in keep]
        return (-near[0], -near[1], -near[2]), math.sqrt(_dot(near, near))


def _nearest(pts) -> tuple[tuple, tuple]:
    """The point of the simplex on these 1 to 4 points that is nearest the origin, and the points it lies between."""
    if len(pts) == 4:
        for i in range(4):
            a, b, c = (pts[k] for k in range(4) if k != i)
            n = _cross(_sub(b, a), _sub(c, a))
            if _dot(n, _sub(pts[i], a)) * -_dot(n, a) <= 0:
                break
        else:
            return (0.0, 0.0, 0.0), (0, 1, 2, 3)  # the origin is inside
    best = None
    for count in range(1, min(len(pts), 3) + 1):
        for keep in itertools.combinations(range(len(pts)), count):
            a = pts[keep[0]]
            if count == 1:
                p = a
            elif count == 2:
                e = _sub(pts[keep[1]], a)
                length = _dot(e, e)
                t = -_dot(a, e) / length if length else 0.0
                if not 0 < t < 1:
                    continue
                p = (a[0] + t * e[0], a[1] + t * e[1], a[2] + t * e[2])
            else:
                e, f = _sub(pts[keep[1]], a), _sub(pts[keep[2]], a)
                ee, ef, ff = _dot(e, e), _dot(e, f), _dot(f, f)
                area = ee * ff - ef * ef
                if area <= 1e-14 * ee * ff:
                    continue
                s = (-_dot(a, e) * ff + _dot(a, f) * ef) / area
                t = (-_dot(a, f) * ee + _dot(a, e) * ef) / area
                if s <= 0 or t <= 0 or s + t >= 1:
                    continue
                p = (a[0] + s * e[0] + t * f[0], a[1] + s * e[1] + t * f[1], a[2] + s * e[2] + t * f[2])
            square = _dot(p, p)
            if best is None or square < best[0]:
                best = (square, p, keep)
    return best[1], best[2]


class _Cut:
    """A box cut by planes: each face a ring of corners, counter-clockwise seen from outside."""

    def __init__(self, lo, hi):
        self.corners = dict(enumerate(itertools.product(*zip(lo, hi))))
        self.faces = [[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]]
        self.next = 8

    def cut(self, n, h: float) -> bool:
        """Take off what lies past the plane n.p = h. False, with nothing changed, when that cannot be done."""
        past = {i: _dot(n, p) - h for i, p in self.corners.items()}
        side = {i: 0 if abs(d) <= 1e-10 else 1 if d > 0 else -1 for i, d in past.items()}
        if 1 not in side.values():
            return False
        made: dict = {}
        fresh: dict = {}

        def crossing(a, b):
            a, b = min(a, b), max(a, b)
            if (a, b) not in made:
                t = past[a] / (past[a] - past[b])
                p, q = self.corners[a], self.corners[b]
                made[a, b] = self.next + len(made)
                fresh[made[a, b]] = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]), p[2] + t * (q[2] - p[2]))
            return made[a, b]

        faces, step = [], {}
        for face in self.faces:
            if all(side[i] <= 0 for i in face):
                faces.append(face)
                continue
            ring = []
            for a, b in zip(face, face[1:] + face[:1]):
                if side[a] <= 0:
                    ring.append(a)
                if side[a] * side[b] < 0:
                    ring.append(crossing(a, b))
            if len(ring) < 3:
                continue
            faces.append(ring)
            on = [i for i in ring if side.get(i, 0) == 0]
            if len(on) == 2:  # the new face meets this one along on's two corners
                a, b = on if ring[(ring.index(on[0]) + 1) % len(ring)] == on[1] else on[::-1]
                step[b] = a
        if len(step) < 3:
            return False
        ring = [min(step)]
        while step.get(ring[-1]) not in (None, ring[0]) and len(ring) < len(step):
            ring.append(step[ring[-1]])
        if step.get(ring[-1]) != ring[0]:
            return False
        self.faces = faces + [ring]
        self.next += len(made)
        used = {i for f in self.faces for i in f}
        self.corners = {i: p for i, p in {**self.corners, **fresh}.items() if i in used}
        return True


def _planes(hull: Points, few: int, many: int, margin: float) -> tuple[list[tuple], list[tuple], list[tuple]]:
    """Planes cut around the hull until the shape has `many` corners: its corners; its corners when it last had no
    more than `few`; and the planes touching the true hull, as (direction, distance)."""
    lo = [float(v.min()) for v in (hull.x, hull.y, hull.z)]
    hi = [float(v.max()) for v in (hull.x, hull.y, hull.z)]
    shape = _Cut([v - margin for v in lo], [v + margin for v in hi])
    planes = [((-1.0, 0.0, 0.0), -lo[0]), ((1.0, 0.0, 0.0), hi[0]), ((0.0, -1.0, 0.0), -lo[1]),
              ((0.0, 1.0, 0.0), hi[1]), ((0.0, 0.0, -1.0), -lo[2]), ((0.0, 0.0, 1.0), hi[2])]
    out: dict = {}
    kept = first = shape.corners
    while True:
        out = {i: out.get(i) or hull.out(p) for i, p in shape.corners.items()}
        if len(shape.corners) > many:
            break  # one plane too many
        kept = dict(shape.corners)
        if len(kept) <= few:
            first = kept
        i = min(out, key=lambda k: (-round(out[k][1], 9), shape.corners[k]))
        way, far = out[i]
        if far <= 2 * margin:
            break
        n = (way[0] / far, way[1] / far, way[2] / far)
        h = hull.furthest(n)[1]
        if shape.cut(n, h + margin):
            planes.append((n, h))
        if i in shape.corners:  # it could not be taken off
            out[i] = ((0.0, 0.0, 0.0), 0.0)
    return [kept[i] for i in sorted(kept)], [first[i] for i in sorted(first)], planes


def _whole(p) -> tuple[int, int, int]:
    return tuple(math.floor(v + 0.5) for v in p)


def _micrometres(p) -> tuple[int, int, int]:
    return _whole(tuple(v * 1e6 for v in p))


class Solid:
    """The convex hull of points in whole micrometres, in whole numbers: no rounding, so a point is outside a face,
    on it or inside it, and never nearly."""

    def __init__(self, pts):
        pts = sorted(set(pts))
        a = pts[0]
        b = max(pts, key=lambda p: (_dot(_sub(p, a), _sub(p, a)), p))

        def width(p):
            c = _cross(_sub(b, a), _sub(p, a))
            return _dot(c, c), p
        c = max(pts, key=width)
        n = _cross(_sub(b, a), _sub(c, a))
        d = max(pts, key=lambda p: (abs(_dot(n, _sub(p, a))), p))
        if _dot(n, _sub(d, a)) > 0:
            b, c = c, b
        self.faces: dict[int, tuple] = {}  # number: its three corners, its normal, the
        # normal.corner, its unit normal
        self.edges: dict[tuple, int] = {}  # (from, to): the face on its left
        self.around: dict[tuple, set] = {}  # corner: its faces
        self.next = 0
        for f in ((a, b, c), (a, d, b), (b, d, c), (c, d, a)):
            self._face(*f)
        for p in pts:
            self.add(p)

    def _face(self, a, b, c) -> int:
        i = self.next
        self.next += 1
        n = _cross(_sub(b, a), _sub(c, a))
        self.faces[i] = (a, b, c, n, _dot(n, a), _unit(n))
        for e in ((a, b), (b, c), (c, a)):
            self.edges[e] = i
            self.around.setdefault(e[0], set()).add(i)
        return i

    def add(self, p) -> tuple[list[int], set]:
        """Grow the hull to p: the new faces, and the corners whose faces changed. A face p lies on goes too, so a
        corner left inside a flat side is no corner."""
        seen = {i: _dot(f[3], p) - f[4] for i, f in self.faces.items()}
        gone = {i for i, d in seen.items() if d >= 0}
        if not any(seen[i] > 0 for i in gone):
            return [], set()
        rim, changed = [], set()
        for i in sorted(gone):
            a, b, c = self.faces[i][:3]
            rim += [e for e in ((a, b), (b, c), (c, a)) if self.edges[e[1], e[0]] not in gone]
        for i in gone:
            a, b, c = self.faces.pop(i)[:3]
            for e in ((a, b), (b, c), (c, a)):
                del self.edges[e]
                self.around[e[0]].discard(i)
                changed.add(e[0])
        for q in changed:
            if not self.around[q]:
                del self.around[q]
        return [self._face(a, b, p) for a, b in rim], changed

    def planes(self, *corners, grain: float = 1e4) -> dict[tuple, tuple]:
        """One face of each plane at these corners. A flat side's triangles, whose corners are rounded, lie in planes
        a hair apart: two whose normals agree to 1 in `grain` count as one."""
        out = {}
        for i in sorted(set().union(*(self.around[q] for q in corners))):
            f = self.faces[i]
            n = f[5]
            out.setdefault((round(n[0] * grain), round(n[1] * grain), round(n[2] * grain)), f)
        return out

    def normals(self) -> list[tuple]:
        """Each face's unit normal and one of its corners."""
        return [(f[5], f[0]) for f in self.faces.values()]


def _outward(normals) -> tuple[float, tuple]:
    """A way out past all the faces with these normals, and how fast the slowest of them is left behind (0 or less
    for none): the faces' mean, leaned again and again toward the one it faces least."""
    way, best = (0.0, 0.0, 0.0), (0.0, (0.0, 0.0, 0.0))
    for n in normals:
        way = (way[0] + n[0], way[1] + n[1], way[2] + n[2])
    for _ in range(60):
        if _dot(way, way) < 1e-6:
            break
        unit = _unit(way)
        least, worst = min((_dot(n, unit), n) for n in normals)
        best = max(best, (least, unit))
        if least > 0.3:
            break
        way = (way[0] + worst[0], way[1] + worst[1], way[2] + worst[2])
    return best


def _spread(solid: Solid, margin: int) -> list[tuple] | None:
    """Each corner moved out so every face is at least `margin` micrometres further out, or None for a hull with
    a corner too sharp to move so."""
    out = []
    for p in sorted(solid.around):
        least, way = _outward([f[5] for f in solid.planes(p).values()])
        if least < 0.05:
            return None
        out.append(_whole(tuple(v + w * margin / least for v, w in zip(p, way))))
    return out


def _triples(count: int, known: dict = {}) -> np.ndarray:
    if count not in known:
        known[count] = np.array(list(itertools.combinations(range(count), 3))).T
    return known[count]


def _merged(solid: Solid, u, v, touching: np.ndarray):
    """The point to put in place of corners u and v, outside every face of both: (how far it stands out, the point
    in micrometres, the way out), or None. Three of the faces' planes meet at it. `touching` is planes
    that touch the true hull, so the furthest a point is past one of them stands for how far it stands out."""
    way = _sub(v, u)
    # Planes this much apart are a few micrometres apart at the corners, which _outside makes up for.
    grain = min(max(math.sqrt(_dot(way, way)) / 5, 100.0), 1e5)
    rows = [(*f[5], _dot(f[5], _sub(f[0], u))) for f in solid.planes(u, v, grain=grain).values()]
    if not 3 <= len(rows) <= CROWDED:
        return None
    flat = np.array(rows)
    a, b, c = (flat[k].T for k in _triples(len(rows)))
    bc = _cross(b, c)
    det = a[0] * bc[0] + a[1] * bc[1] + a[2] * bc[2]
    meet = np.abs(det) > 1e-7
    if not meet.any():
        return None
    a, b, c, det = a[:, meet], b[:, meet], c[:, meet], det[meet]
    bc, ca, ab = _cross(b, c), _cross(c, a), _cross(a, b)
    x, y, z = ((a[3] * bc[k] + b[3] * ca[k] + c[3] * ab[k]) / det for k in range(3))
    past = flat[:, 0, None] * x + flat[:, 1, None] * y + flat[:, 2, None] * z - flat[:, 3, None]
    good = past.min(axis=0) >= -0.01
    if not good.any():
        return None
    x, y, z = x[good] + u[0], y[good] + u[1], z[good] + u[2]
    stands = touching[:, 0, None] * x + touching[:, 1, None] * y + touching[:, 2, None] * z - touching[:, 3, None]
    stands = np.round(stands.max(axis=0), 3)
    best, *p = min(zip(stands.tolist(), x.tolist(), y.tolist(), z.tolist()))
    way = (0.0, 0.0, 0.0)
    for row in rows:
        way = (way[0] + row[0], way[1] + row[1], way[2] + row[2])
    return best, tuple(p), way


def _outside(solid: Solid, corners, at, way, furthest: float = 32):
    """The point `at`, to the micrometre, pushed out until it is outside every face of these corners, or None when
    that takes more than `furthest` micrometres."""
    length = math.sqrt(_dot(way, way))
    if not length:
        return None
    faces = [solid.faces[i] for q in corners for i in solid.around[q]]
    push = 0
    while push <= furthest:
        p = _whole(tuple(x + push * w / length for x, w in zip(at, way)))
        if all(_dot(f[3], p) >= f[4] for f in faces):
            return p
        push = 2 * push or 1
    return None


def _merge(solid: Solid, touching: np.ndarray, limit: int) -> bool:
    """Merge the solid's corners, two at a time, until it has at most `limit`; False when it gets stuck."""
    queue: list[tuple] = []
    planes = {q: set(solid.planes(q)) for q in solid.around}
    changed = dict.fromkeys(solid.around, 0)  # when each corner's planes last changed
    touched = dict.fromkeys(solid.around, 0)  # when its faces did
    clock = 0

    waiting: set = set()

    def consider(u, v):
        u, v = min(u, v), max(u, v)
        if (u, v) in waiting:
            return  # it will be worked out again when its turn comes
        n, m = (solid.faces[solid.edges[e]][5] for e in ((u, v), (v, u)))
        if _dot(n, m) > 1 - 1e-9:
            return  # an edge across a flat side: there is nothing to gain
        found = _merged(solid, u, v, touching)
        if found:
            waiting.add((u, v))
            heapq.heappush(queue, (found[0], u, v, clock, found))

    for u, v in sorted(e for e in solid.edges if e[0] < e[1]):
        consider(u, v)
    while len(solid.around) > limit:
        if not queue:
            return False
        _, u, v, when, (_, at, way) = heapq.heappop(queue)
        waiting.discard((u, v))
        if (u, v) not in solid.edges:
            continue
        if max(changed[u], changed[v]) > when:  # worked out before its planes changed
            consider(u, v)
            continue
        p = _outside(solid, (u, v), at, way)
        if p is None:
            if max(touched[u], touched[v]) > when:
                consider(u, v)
            continue
        new, old = solid.add(p)
        if not new:
            continue
        clock += 1
        neighbours = {q for i in new for q in solid.faces[i][:3]}
        for q in old | neighbours:
            touched[q] = clock
            now = set(solid.planes(q)) if q in solid.around else None
            if now != planes.get(q):
                planes[q], changed[q] = now, clock
        sides = {e for i in new for e in itertools.permutations(solid.faces[i][:3], 2)}
        for u, v in sorted(e for e in sides if e[0] < e[1]):
            consider(u, v)
    return True


def _holds(solid: Solid, pts: np.ndarray) -> bool:
    """Whether every point, in metres, is inside."""
    for n, a in solid.normals():
        if float((pts[:, 0] * n[0] + pts[:, 1] * n[1] + pts[:, 2] * n[2]).max()) * 1e6 > _dot(n, a):
            return False
    return True


def _join(solid: Solid, near: float) -> None:
    """Make one corner of any two nearer than `near` micrometres, as at a cone's point. Two on an edge as thin as a
    knife's can stay two: there is no near place outside every face of both."""
    left: set = set()
    while True:
        pairs = [(_dot(_sub(v, u), _sub(v, u)), u, v) for u, v in solid.edges if u < v and (u, v) not in left]
        square, u, v = min(pairs, default=(None, None, None))
        if u is None or square >= near * near:
            return
        left.add((u, v))
        _, way = _outward([f[5] for f in solid.planes(u, v).values()])
        p = _outside(solid, (u, v), tuple((a + b) / 2 for a, b in zip(u, v)), way, 4 * near)
        if p is not None:
            solid.add(p)


def reduce_hull(pts: np.ndarray, limit: int) -> tuple[list[tuple], int, float] | None:
    """A convex shape of at most `limit` corners around these points, in metres: its corners, to the micrometre and
    sorted; how many corners the points' own hull has; and the growth, the furthest the shape stands out from that
    hull. None when no shape could be made, which is a fault."""
    import manifold3d

    from greenware.measure.surface import point_faces

    # About the points' own middle, as Manifold's tolerance grows with the distance from the origin.
    mid = [round(float(v), 6) for v in (pts.min(axis=0) + pts.max(axis=0)) / 2]
    pts = pts - np.array(mid)
    mesh = manifold3d.Manifold.hull_points(np.unique(np.round(pts, 6), axis=0)).to_mesh64()
    faces = np.round(np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3], 6)[np.asarray(mesh.tri_verts)]
    corners = np.unique(faces.reshape(-1, 3), axis=0)
    hull = Points(corners)
    near = float((corners.max(axis=0) - corners.min(axis=0)).max()) * 1e6 * NEAR
    for margin in (MARGIN_UM, 4 * MARGIN_UM, 16 * MARGIN_UM):  # the first holds them all; the rest are a guard
        start = None
        if len(corners) <= START:
            true = Solid([_micrometres(p) for p in hull.rows])
            start = _spread(true, margin)
            planes = [(n, _dot(n, a) * 1e-6) for n, a in true.normals()]
        wrapped, few, cuts = _planes(hull, limit, START_WRAPPED if start is None else limit, margin * 1e-6)
        if start is None:
            start, planes = [_micrometres(p) for p in wrapped], cuts
        merged, plain = Solid(start), Solid([_micrometres(p) for p in few])
        _join(merged, near)
        _merge(merged, np.array([(*n, h * 1e6) for n, h in planes]), limit)
        found = []
        for solid in (merged, plain):
            _join(solid, near)
            if len(solid.around) <= limit and _holds(solid, pts):
                growth = max(hull.out(tuple(v * 1e-6 for v in p))[1] for p in solid.around)
                found.append((round(growth, 9), sorted(solid.around)))
        if found:
            break
    else:
        return None
    _, best = min(found)
    growth = max(float(point_faces(np.array(p) * 1e-6, faces).min()) for p in best)
    points = [tuple(round((v + round(m * 1e6)) * 1e-6, 6) + 0.0 for v, m in zip(p, mid)) for p in best]
    return points, len(corners), math.sqrt(growth)
