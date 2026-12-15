"""A weathered boulder with a light mineral vein and a dark base."""
import numpy as np

from greenware import Asset, draw, geom, mesh, sphere

PARAMS = {"edge": .073, "erosion": .32}


def build(p):
    rock = draw(sphere(.62, rings=15, segments=34))
    points, old = np.unique(np.round(rock.positions, 7), axis=0, return_inverse=True)
    faces = old.ravel()[rock.indices]
    x, y, z = points.T
    lumps = .087 * np.sin(9*x + y) * np.cos(8*z - 4*y) + .036 * np.cos(24*y + 5*z)
    points = points * (1 + lumps)[:, None] * [1.31, .89, .82]
    points[:, 0] += .21 * points[:, 2]
    points, faces = geom.smooth_mesh(points, faces, amount=p.erosion, iterations=2)
    points, faces = geom.remesh(points, faces, edge=p.edge)
    points[:, 2] -= points[:, 2].min()

    x, y, z = points.T
    tint = .56 + .37 * z + .06 * np.cos(12*x + 5*y)
    vein = np.exp(-((z - .49 + .23*x - .06*np.sin(7*y)) / .046)**2)
    rgb = tint[:, None] * [.32, .36, .41] + vein[:, None] * [.34, .28, .19]
    a = Asset("moraine")
    a.material("slate", base_color=(1, 1, 1, 1), roughness=.93)
    a.part(mesh(points, faces, colors=rgb), group="boulder", material="slate")
    a.targets(closed=["boulder"])
    return a
