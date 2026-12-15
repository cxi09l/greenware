"""The scene and the ground asset share these exact heights in metres."""
from math import exp, hypot, sin

from greenware import terrain

PORCH = (4., 4.)
BASE = (6., 5.5)
TRAIL = [(-1., -12., .38), (1., -8., .62), (5., -5., 1.08), (4., -1., 1.63), (4., 2., 1.87)]


def hillside(seed):
    def surface(x, y):
        slope = .14 * (y + 7) + .065 * x
        ridge = 3.3 * exp(-((x + 5.) / 9)**2 - ((y - 11.) / 5)**2)
        recess = 2.6 * exp(-((x + 6.) / 5.)**2 - ((y + 3.) / 4.1)**2)
        rim = 1.75 * max(0., 1. - min((x+16.)/5., (y+12.)/4.))**2
        return (1.1 + slope + ridge - recess + rim + .49 * terrain.noise(x, y, seed=seed, spacing=5.8)
                + .16 * terrain.noise(x, y, seed=seed + 7, spacing=1.6) + .18 * sin(.7 * x + .4 * y))

    ground = terrain.Ground.from_function(surface, cells=(64, 48), cell=.5, origin=(-16, -12))
    ground = ground.trail(TRAIL, width=1.65, shoulder=.9)
    ground = ground.pad(PORCH, BASE, height=1.87, shoulder=1.5)
    return ground.pool((-16., -12., 0., 4.), level=.12)


def path_distance(x, y):
    nearest = 100.
    for p, q in zip(TRAIL, TRAIL[1:]):
        a, b = x - p[0], y - p[1]
        dx, dy = q[0] - p[0], q[1] - p[1]
        t = min(1., max(0., (a*dx + b*dy) / (dx*dx + dy*dy)))
        nearest = min(nearest, hypot(a - t*dx, b - t*dy))
    return nearest


def grove(ground, count):
    def clearing(p):
        x, y, z = p.at
        return (z > .37 and abs(x) < 14.7 and abs(y) < 10.8 and path_distance(x, y) > 2.15
                and not (x < 8 and -10 < y < 1 and x > -10))

    return ground.scatter(count, seed=142, prefix="spruce", spacing=2., max_slope=32,
                          exclude=[(*PORCH, 5.25)], allow=clearing)
