"""Afterglow's cargo trousers, shaped from her measurements.

The cloth is one grid of quads. Half rings wrap the seat from the front seam to the back
seam. At the fork the open half ring closes through the inseam, and whole rings run down
the leg into the boot. Each point stands off the body by the ease below, is evened out so
the cloth hangs past hollows, then takes a few folds. The left half is built and mirrored.

Millimetres, +Z up, front -Y, as in figure.py. Change EASE for a slimmer or looser cut.
"""
import numpy as np
from scipy.spatial import cKDTree
from wardrobe import first_hit, surface_tree, vertex_normals

# How far the cloth stands off the body at each height: (height, ease).
EASE = [(236, 2.), (270, 4.), (300, 17.), (345, 27.), (430, 26.), (520, 21.), (640, 22.), (740, 22.),
        (800, 22.), (870, 23.), (930, 18.), (990, 8.), (1130, 5.)]
WAIST, HEM = 1128., 236.
FORK_DROP = 16.            # how far the inseam hangs below the body
AROUND, INSEAM = 26, 14    # quads around half the seat, and across the inside of the leg
SEAT_ROWS, LEG_ROWS = 15, 46

CLOTH = ('#383144', .82, 0., '#000000', 1, True)
PANEL = ('#2b2535', .84, 0., '#000000', 1, True)
STRIPE = ('#c92466', .5, .02, '#000000', 1, True)
STUD = ('#cdaeb9', .31, .63, '#000000', 1, True)


def _ease(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def ease_at(z):
    height, amount = np.array(EASE).T
    return np.interp(z, height, amount)


class Body:
    """Rays and clearance against the layers under the trousers: skin and the base layer."""

    def __init__(self, layers):
        self.layers = []
        for points, faces in layers:
            corner = points[faces]
            used = (corner[:, :, 2] > 190).all(1) & (corner[:, :, 2] < 1180).all(1) \
                & (np.abs(corner[:, :, 0]) < 300).all(1)
            triangles, rows = corner[used] * .001, np.unique(faces[used])
            normals = vertex_normals(points, faces)[rows]
            self.layers.append((triangles, surface_tree(triangles), points[rows], normals, cKDTree(points[rows])))
        self.points = self.layers[0][2]

    def radius(self, origin, direction):
        """Distance along each ray to the outermost layer."""
        far = np.zeros(len(origin))
        for triangles, tree, *_ in self.layers:
            reach = first_hit(origin * .001, direction, triangles, *tree, .26) * 1000
            found = np.isfinite(reach)
            if found.any():
                far = np.maximum(far, np.interp(np.arange(len(reach)), np.flatnonzero(found), reach[found]))
        return far

    def clear(self, q, margin):
        """Move points that come closer to a layer than the margin back out from it."""
        for _, _, points, normals, near in self.layers:
            _, i = near.query(q)
            depth = np.einsum('ij,ij->i', q - points[i], normals[i])
            q = q + normals[i] * np.clip(margin - depth, 0, 40)[:, None]
        return q


def _spin(angle):
    return np.stack([np.cos(angle), np.sin(angle), np.zeros_like(angle)], -1)


def _leg_axis(marks, z):
    """Centre of the left leg at height z."""
    knots = [marks['left_foot'], marks['left_lower_leg'], marks['left_upper_leg']]
    heights = [k[2] for k in knots]
    x = np.interp(z, heights, [k[0] for k in knots])
    y = np.interp(z, heights, [14., -2., 4.])
    return np.stack([x, y, z], -1)


def _smooth(q, edges, count, fixed, rounds):
    for _ in range(rounds):
        mean = np.zeros_like(q)
        np.add.at(mean, edges[:, 0], q[edges[:, 1]])
        q = np.where(fixed[:, None], q, .5 * q + .5 * mean / count[:, None])
    return q


def _half(body, marks):
    """The left half: points, quads as triangles, and the grid of the leg columns."""
    fork = body.points[np.abs(body.points[:, 0]) < 8][:, 2].min() - FORK_DROP
    split = fork + 46
    points, faces = [], []

    def add(q):
        start = sum(map(len, points))
        points.append(q)
        return np.arange(start, start + len(q))

    def quads(a, b, c, d):
        faces.extend([np.stack([a, b, c], -1), np.stack([a, c, d], -1)])

    turn = np.linspace(-np.pi / 2, np.pi / 2, AROUND + 1)
    rows = []
    for z in np.linspace(WAIST, split, SEAT_ROWS):
        centre = np.tile([0., 6., z], (AROUND + 1, 1))
        way = _spin(turn)
        q = centre + way * (body.radius(centre, way) + ease_at(z))[:, None]
        q[[0, -1], 0] = 0
        rows.append(add(q))
    for up, down in zip(rows, rows[1:]):
        quads(up[:-1], down[:-1], down[1:], up[1:])

    # The inseam swings from the back seam under the fork to the front seam.
    top = points[-1]
    t = np.linspace(0, 1, INSEAM + 1)[1:-1]
    seam = top[-1] + (top[0] - top[-1]) * t[:, None]
    seam[:, 2] -= (split - fork) * np.sin(np.pi * t) ** .7
    ring = np.r_[rows[-1], add(seam)]
    start = np.concatenate(points)[ring]

    count = len(ring)
    axis = _leg_axis(marks, start[:, 2])
    first = np.unwrap(np.arctan2(start[:, 1] - axis[:, 1], start[:, 0] - axis[:, 0]))
    even = first[0] + np.arange(count) * 2 * np.pi / count
    columns = [ring]
    for s in np.linspace(0, 1, LEG_ROWS + 1)[1:]:
        z = start[:, 2] + (HEM - start[:, 2]) * s
        angle = first + (even - first) * _ease(s / .35)
        centre, way = _leg_axis(marks, z), _spin(angle)
        q = centre + way * (body.radius(centre, way) + ease_at(z))[:, None]
        q[:, 0] = np.maximum(q[:, 0], 4.)
        columns.append(add(q))
    for up, down in zip(columns, columns[1:]):
        quads(up, down, np.roll(down, -1), np.roll(up, -1))
    return np.concatenate(points), np.concatenate(faces), np.array(columns)


def _folds(q, marks):
    """How far the cloth lifts in folds: bunched over the boot, drawn at the knee and the hip."""
    x, y, z = q.T
    axis = _leg_axis(marks, z)
    a = np.arctan2(y - axis[:, 1], x - axis[:, 0])
    boot = np.exp(-((z - 335) / 52) ** 2)
    knee = np.exp(-((z - marks['left_lower_leg'][2] + 10) / 80) ** 2) * (.55 + .45 * np.sin(a))
    hip = np.exp(-((z - 850) / 60) ** 2) * np.clip(-np.sin(a), 0, 1)
    long = np.exp(-((z - 640) / 170) ** 2)
    return (6.5 * boot * np.sin(z / 8.6 + 1.5 * np.sin(a + .6)) + 4.5 * knee * np.sin(z / 12.5 + 1.9 * np.cos(a))
            + 2.6 * hip * np.sin(z / 11 - 2.2 * a) + 2.2 * long * np.sin(3 * a + z / 90))


def _patch(surface, tree, normals, marks, angles, heights, thickness, edge):
    """A panel laid on the cloth of the left leg, rounded over its outline and closed to the cloth."""
    u, v = np.meshgrid(np.linspace(-1, 1, len(angles)), np.linspace(-1, 1, len(heights)))
    a, z = np.meshgrid(angles, heights)
    centre = _leg_axis(marks, z.ravel())
    way = _spin(a.ravel())
    reach = first_hit(centre * .001, way, surface, *tree, .3) * 1000
    q = centre + way * reach[:, None]
    lift = thickness * np.minimum(_ease((1 - np.abs(u)) / edge), _ease((1 - np.abs(v)) / edge)).ravel() - 1.
    q = q + way * lift[:, None]
    grid = np.arange(q.shape[0]).reshape(u.shape)
    p, r, s, t = grid[:-1, :-1].ravel(), grid[:-1, 1:].ravel(), grid[1:, 1:].ravel(), grid[1:, :-1].ravel()
    faces = np.concatenate([np.stack([p, r, s], -1), np.stack([p, s, t], -1)])
    side = np.cross(q[faces[:, 1]] - q[faces[:, 0]], q[faces[:, 2]] - q[faces[:, 0]])
    if np.einsum('ij,ij->', side, way[faces[:, 0]]) < 0:
        faces = faces[:, [0, 2, 1]]
    return q, faces


def trousers(layers, marks):
    """Pieces as (style, points, faces, normals), both legs. `layers` are the (points, faces) underneath."""
    body = Body(layers)
    q, f, columns = _half(body, marks)
    edges = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    edges = np.unique(np.concatenate([edges, edges[:, ::-1]]), axis=0)
    count = np.bincount(edges[:, 0], minlength=len(q)).astype(float)
    ends = (q[:, 2] > WAIST - 1) | (q[:, 2] < 262)
    seam = q[:, 0] < .01
    for _ in range(6):
        # Even the cloth out, then hold it off the body again, so it spans hollows.
        q = _smooth(q, edges, count, ends, 9)
        q[seam, 0] = 0
        q[~seam, 0] = np.maximum(q[~seam, 0], 4.)
        q = body.clear(q, np.minimum(ease_at(q[:, 2]) * .8, 12.))
        q[seam, 0] = 0
    n = vertex_normals(q, f)
    if np.einsum('ij,ij->', n, q - _leg_axis(marks, q[:, 2])) < 0:
        f, n = f[:, [0, 2, 1]], -n
    q = q + n * (_folds(q, marks) * _ease((q[:, 0] - 4) / 40))[:, None]
    q = body.clear(q, np.minimum(ease_at(q[:, 2]) * .6, 5.))
    q[seam, 0] = 0

    n = vertex_normals(q, f)
    n[seam, 0] = 0
    n /= np.linalg.norm(n, axis=1)[:, None]
    out = [(CLOTH, q, f, n)]

    surface = q[f] * .001
    tree = surface_tree(surface)
    lay = lambda *a: _patch(surface, tree, n, marks, *a)
    # Side stripe, then the cargo pocket and its flap over it.
    out.append((STRIPE, *lay(np.linspace(-.1, .1, 4), np.linspace(905, 306, 60), 2.6, .3), None))
    out.append((CLOTH, *lay(np.linspace(-.62, .72, 13), np.linspace(735, 575, 13), 13., .3), None))
    out.append((PANEL, *lay(np.linspace(-.67, .77, 13), np.linspace(752, 700, 7), 17., .3), None))
    out.append((STUD, *lay(np.linspace(-.02, .12, 6), np.linspace(718, 707, 5), 20., .8), None))
    # Bands at the waist and over the boot.
    out.append((PANEL, *lay(np.linspace(-np.pi, np.pi, 33), np.linspace(306, 280, 5), 3.5, .5), None))

    both = []
    for style, p, t, m in out:
        both.append((style, p, t, m))
        mirror = np.array([-1., 1., 1.])
        both.append((style, p * mirror, t[:, [0, 2, 1]], None if m is None else m * mirror))
    return both
