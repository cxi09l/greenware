"""Nineteen small mesh() parts in a grid, all turned the same way.

Places 6 m apart on both axes lie one behind the other seen from yaw 135. So the same cube face in two
parts (cubes_edge and cubes_half, both built from one cube) lands in the same spot of that view, a hair
apart from rounding (about 1e-8 of the view). Turned by (0.7, 13.3, 101.9), GEOS's exact join of that
view's triangles fails on those near edges (GEOS 3.14.1: "found non-noded intersection"). The other
parts set the view's frame: take any one away and the exact join no longer fails. Cut down from a
crossing test.
"""
import numpy as np

from greenware import Asset, mesh

PARAMS = {"turn_x": 0.0, "turn_y": 0.0, "turn_z": 0.0}
F = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4],
     [1, 5, 7], [1, 7, 3]]


def block(lo, hi):
    corners = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=float)
    return (np.array(lo, dtype=float) + corners * (np.array(hi, dtype=float) - np.array(lo, dtype=float)))[np.array(F)]


def quad(a, b, c, d):
    return np.array([a, b, c, d], dtype=float)[np.array([[0, 1, 2], [0, 2, 3]])]


def sphere(centre, rings=20, around=24, spin=0.0):
    def at(i, j):
        polar, turn = np.pi * i / rings, 2 * np.pi * j / around + spin
        return np.array(centre) + np.array([np.cos(polar), np.sin(polar) * np.cos(turn), np.sin(polar) * np.sin(turn)])
    tris = []
    for i in range(rings):
        for j in range(around):
            a, b, c, d = at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)
            if i > 0:
                tris.append([a, b, d])
            if i < rings - 1:
                tris.append([b, c, d])
    return np.array(tris)


def mobius(n=40, width=0.4):
    def at(i, s):
        u = 2 * np.pi * i / n
        return np.array([(1 + s * np.cos(u / 2)) * np.cos(u), (1 + s * np.cos(u / 2)) * np.sin(u), s * np.sin(u / 2)])
    tris = []
    for i in range(n):
        a, b, c, d = at(i, -width), at(i, width), at(i + 1, width), at(i + 1, -width)
        tris += [[a, b, c], [a, c, d]]
    return np.array(tris)


def folded(path, y0=0.0, y1=1.0):
    return np.concatenate([quad((x0, y0, z0), (x1, y0, z1), (x1, y1, z1), (x0, y1, z0))
                           for (x0, z0), (x1, z1) in zip(path, path[1:])])


def wall(x, y, z0, z1):
    return quad((x, -y, z0), (x, y, z0), (x, y, z1), (x, -y, z1))


FLAT = quad((-1, -0.2, 3), (1, -0.2, 3), (1, 0.2, 3), (-1, 0.2, 3))
CUBE = block((0, 0, 0), (1, 1, 1))
# Each part's place in a grid five wide, 6 m apart. Places 12 and 14 stay empty.
PARTS = {
    0: ("table", np.concatenate([block((0, 0, 0.7), (1.2, 0.8, 0.75))]
                                + [block((x, y, 0), (x + 0.05, y + 0.05, 0.7)) for x in (0.05, 1.1) for y in (0.05, 0.7)])),
    1: ("stairs", np.concatenate([block((0, 0, 0), (1, 1, 0.5)), block((0.5, 0, 0.5), (1.5, 1, 1))])),
    2: ("plinth", np.concatenate([block((0, 0, 0), (2, 2, 0.5)), block((0.75, 0.75, 0.5), (1.25, 1.25, 1.5))])),
    3: ("side_by_side", np.concatenate([CUBE, block((1, 0.5, 0), (2, 1.5, 1))])),
    4: ("ell", np.concatenate([block((0, 0, 0), (1, 0.1, 1)), block((0, 0.1, 0), (0.1, 1, 1))])),
    5: ("shelf", np.concatenate([block((0, 0, 0), (0.05, 0.3, 1)), block((0.95, 0, 0), (1, 0.3, 1)),
                                 block((0.05, 0, 0.5), (0.95, 0.3, 0.55))])),
    6: ("flush_overhang", np.concatenate([CUBE, block((0.5, 0.5, 1), (1.5, 1.5, 2))])),
    7: ("fin_on_ridge", np.concatenate([np.array([[(-1, 0, 1), (1, 0, 1), (0, 0, 2)]], dtype=float),
                                        quad((0, -1, 1), (1.5, -1, 0), (1.5, 1, 0), (0, 1, 1)),
                                        quad((0, 1, 1), (-1.5, 1, 0), (-1.5, -1, 0), (0, -1, 1))])),
    8: ("wall_on_strip", np.concatenate([FLAT, wall(0, 0.1, 3, 3.5)])),
    9: ("wall_at_rim", np.concatenate([FLAT, wall(1, 0.1, 2.5, 3.5)])),
    10: ("cubes_corner", np.concatenate([CUBE, block((1, 1, 1), (2, 2, 2))])),
    11: ("cubes_edge", np.concatenate([CUBE, block((1, 1, 0), (2, 2, 1))])),
    13: ("mobius", mobius()),
    15: ("sphere", sphere((0, 0, 0))),
    16: ("spheres_touch", np.concatenate([sphere((0, 0, 0)), sphere((2, 0, 0), spin=np.pi / 24)])),
    17: ("cubes_half", np.concatenate([CUBE, block((0.5, 0.5, 0.5), (1.5, 1.5, 1.5))])),
    18: ("folded", folded([(0, 0), (2, 0), (1, 1), (1, -1)])),
    19: ("wall_through", np.concatenate([FLAT, wall(0, 0.5, 2.5, 3.5)])),
    20: ("spheres_through", np.concatenate([sphere((0, 0, 0)), sphere((1, 0, 0.3), spin=0.1)])),
}


def build(p):
    a = Asset("near_edges")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    for i, (name, tris) in PARTS.items():
        points, idx = np.unique(tris.reshape(-1, 3), axis=0, return_inverse=True)
        a.part(mesh(points, idx.reshape(-1, 3), two_sided=False, crease_deg=30), group=name, material="grey",
               at=(6 * (i % 5), 6 * (i // 5), 0), turn=(p.turn_x, p.turn_y, p.turn_z))
    return a
