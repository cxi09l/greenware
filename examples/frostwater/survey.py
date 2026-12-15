"""One survey serves both the scene and the built terrain. Coordinates in metres."""
from math import cos, sin, hypot

import numpy as np
from greenware import terrain

SPAN = 5.60
DECK = .78
BANK = DECK - .06
LANDING = SPAN/2 + 1.20
XTENT = 14.7
SOUTH, NORTH = -10.4, 15.2
OUT = [(0., 5.55, BANK), (.32, 6.73, .77), (1.26, 8.15, .93),
       (1.72, 9.87, 1.11), (1.32, 11.2, 1.27), (-.22, 12.93, 1.48),
       (-.65, NORTH, 1.68)]
IN = [(0., -5.55, BANK), (.14, -6.84, .78), (1., -8.62, .91), (1.31, SOUTH, 1.)]
TREES = [
    # Name, root x and y, rotation about the trunk, date of first frost
    ("light", -2.56, 4.96, -22., "late"), ("iron", -4.52, 6.49, 119., "early"),
    ("arc", -2.22, 8.51, 74., "late"), ("beacon", -5.73, 9.03, -8., "late"),
    ("water", 3.07, 5.59, 54., "late"), ("shade", 4.81, 7.68, -24., "early"),
    ("slope", 5.59, 10.66, 154., "late"), ("high", 2.97, 13.07, 31., "early"),
    ("overlook", -4.06, 12.91, -57., "early"), ("shore", 2.90, -4.91, 160., "late"),
    ("twins", 5.44, -6.88, 112., "early"), ("west", -7.05, -6.26, 11., "late"),
]
# A single rider in the foreground patch. Other stands share a bare spike variant.
REEDS = [
    ("rider", -3.14, -1, .087, -18.), ("shore", -3.87, -1, .16, 44.),
    ("rust", -4.26, -1, .053, 132.), ("mint", -5.22, -1, .18, -33.),
    ("drift", -2.10, 1, .167, 57.), ("cinnamon", -2.70, 1, .062, 8.),
    ("star", -3.47, 1, .195, 121.), ("bend", 2.11, 1, .089, 163.),
    ("wake", 2.98, 1, .154, -60.), ("breeze", 3.57, 1, .081, -143.),
    ("south", 2.13, -1, .067, 5.), ("ebb", 2.69, -1, .18, -88.),
]


def smooth(t):
    t = max(0., min(t, 1.))
    return t*t*(3 - 2*t)


def path_distance(x, y):
    path = IN if y < 0 else OUT
    d = abs(x) if abs(y) <= 5.55 else 100.
    for (a, b, _), (u, v, _) in zip(path, path[1:]):
        dx, dy = u-a, v-b
        t = max(0., min(1., ((x-a)*dx+(y-b)*dy)/(dx*dx+dy*dy)))
        d = min(d, hypot(x-a-dx*t, y-b-dy*t))
    return d


def height(x, y):
    """The middle constriction is a bedrock ledge on each bank, opening into bays."""
    d, t = abs(x), abs(y)
    # Flat bearings under the 294 mm sills. Match both the deck and the sloped treads.
    ledge = np.interp(t, [0., 1.4, 2., 2.2, 2.4, 2.8, 3.2, 3.8, 4., 5.5, 15.2],
                      [-1.15, -.76, -.29, -.08, .351, .351, .39, .52, BANK, BANK, 1.7])
    cove = 2.18 + (1.33 if x > 0 else 1.04)*smooth((d-1.2)/3.2)
    cove += (4.72 if x > 0 and y > 0 else 2.55)*smooth((d-4.1)/6.2)
    cove += .41*sin(x*1.25+y*.2) + .17*sin(x*2.1-.4*y) + .16*cos(3*y+x)
    relief = .22*cos(1.4*x+.6*y) + .16*sin(1.6*y) + .15*sin(2.33*x-.8*y)
    relief += .064*cos(3.55*y+x*1.82) + .041*sin(5.8*x+y*4.)
    shelf = max(-1.32, min(.66+.19*sin(x), (t-cove)*.46))
    shelf += (.15+.16*smooth((d-1)/4.))*max(0, t-cove-2.4)
    shelf += relief*(.14 + .86*smooth((t-cove)/1.4))
    shelf += .85*smooth((d-11.7)/2.6)*smooth((t-1.6)/2.8)
    k = smooth((d-1.05)/1.68) + smooth((t-5.5)/2.)
    return float(ledge+(shelf-ledge)*min(1., k))


def survey(water_level):
    if not 0. <= water_level <= .12:
        raise ValueError("Set water_level in metres between 0 and 0.12.")
    g = terrain.Ground.from_function(height, cells=(84, 128), cell=(.35, .20),
                                     origin=(-XTENT, SOUTH))
    for side, path in ((-1, IN), (1, OUT)):
        g = g.trail(path, width=2.30, shoulder=.81)
        g = g.pad((0., side*4.80), (2.22, 1.60), height=BANK, shoulder=.19)
    # Each trunk sits on level ground, with a feathered apron beneath the roots.
    for _, x, y, _, _ in TREES:
        g = g.pad((x, y), (.93, .91), height=g.at(x, y).z, shoulder=.55)
    return g.pool((-XTENT, SOUTH, XTENT, NORTH), level=water_level)


def reed_sites(g, water_level):
    for name, x, bank, depth, turn in REEDS:
        a, b = 0., 6.
        for _ in range(22):
            v = (a+b)/2
            if g.at(x, bank*v).z < water_level-depth:
                a = v
            else:
                b = v
        yield name, x, bank*(a+b)/2, turn


def verify(g, water_level):
    assert BANK-water_level >= .60 and DECK-water_level >= .66
    for s, trail in ((-1, IN), (1, OUT)):
        for x in np.linspace(-.909, .909, 25):
            assert abs(g.at(x, s*LANDING).z-BANK) < 1e-6
            assert abs(g.at(x, s*2.64).z-(DECK-.431)) <= .003
            # Solid ground below the ramp top. No terrain breaks through its boards.
            for t in np.linspace(SPAN/2, LANDING, 25):
                assert g.at(x, s*t).z <= DECK-(t-SPAN/2)*.05+1e-6
        route = [(0., s*LANDING)]+[(x, y) for x, y, z in trail]
        assert min(pt.z for pt in g.route(route, spacing=.12)) >= BANK-1e-5
    for _, x, y, _, _ in TREES:
        assert g.at(x, y).z > water_level+.04 and path_distance(x, y) > 2.40
    for _, x, y, _ in reed_sites(g, water_level):
        assert -.21 < g.at(x, y).z-water_level < -.03 and abs(x) > 1.6
