"""The café terrace's planted bed: a squared stone box on a base course, with a coping and an iron rail.

The origin is at pavement level in the middle of the street face, which faces -Y.
+X runs toward the stair and +Y back onto the café terrace. A piered rail stands
on the coping along the street and the stair end; the other end returns into the
neighbouring house. `step` adds the tread of the way in between bed and stair.
"""
import numpy as np

import palette as P
from arch import pick, rail
from greenware import declare
from kit import Build

PARAMS = {"length": declare.number(1.7, 1.2, 4., unit="m"), "depth": declare.number(1.5, .9, 2.5, unit="m"),
          "height": declare.number(.7, .4, 1., unit="m"), "rail": declare.number(.5, .3, .9, unit="m"),
          "step": declare.number(1.22, 0., 2., unit="m"), "seed": 8}
WALL, COPE = .22, .08


def build(p):
    b = Build("planter_wall")
    rng = np.random.default_rng(p.seed)
    half, deep, top = p.length/2, p.depth, p.height
    body = top-COPE

    def course(x0, x1, y0, y1):
        """Dressed blocks filling one side, with open joints along its longer way."""
        along = x1-x0 > y1-y0
        a0, a1 = (x0, x1) if along else (y0, y1)
        count = max(1, round((a1-a0)/.44))
        step = (a1-a0)/count
        for i in range(count):
            u, v = a0+step*i+.004, a0+step*(i+1)-.004
            lo, hi = ((u, y0, .12), (v, y1, body)) if along else ((x0, u, .12), (x1, v, body))
            b.span(pick(rng, P.ASHLAR), lo, hi, "stone")

    # Base course, reaching below the pavement so no gap opens under it.
    b.span("#C9AF9D", (-half-.035, -.035, -.25), (half+.035, deep+.035, .12), "stone")
    course(-half, half, 0, WALL)
    course(-half, half, deep-WALL, deep)
    course(-half, -half+WALL, WALL, deep-WALL)
    course(half-WALL, half, WALL, deep-WALL)
    # Coping, mitred by letting the long sides run through.
    for y0 in (-.035, deep-WALL-.02):
        b.span("#F6DBC1", (-half-.035, y0, body), (half+.035, y0+WALL+.055, top), "stone")
    for x0 in (-half-.035, half-WALL-.02):
        b.span("#F6DBC1", (x0, WALL+.02, body), (x0+WALL+.055, deep-WALL-.02, top), "stone")

    # Square piers at the two street corners, and the rail standing on the coping between them.
    for s in (-1, 1):
        x = s*(half-.11)
        b.box(P.LIMESTONE, (x, .11, top+.09), (.24, .24, .2), "stone")
        b.box(P.LIME_PALE, (x, .11, top+.215), (.3, .3, .055), "stone")
        b.orb(P.BRASS, (x, .11, top+.275), .045, "brass", 8, 5)
    rail(b, p.length-.46, p.rail, bay=.62, gap=.13, at=(0, .11, top))
    rail(b, deep-.36, p.rail, bay=.62, gap=.13, at=(half-.11, (deep+.2)/2, top), turn=90)

    # Soil, stones and ground cover.
    soil = top-.06
    b.span("#594330", (-half+WALL, WALL, .12), (half-WALL, deep-WALL, soil), "bark")
    wide, run = p.length-2*WALL, deep-2*WALL
    for _ in range(60):
        x, y = rng.uniform(-.46, .46)*wide, WALL+rng.uniform(.04, .96)*run
        b.orb(pick(rng, ("#8C7967", "#A5927D", "#6C5949")), (x, y, soil), float(rng.uniform(.012, .03)), "stone", 6, 3)
    for _ in range(26):
        x, y = rng.uniform(-.44, .44)*wide, WALL+rng.uniform(.08, .92)*run
        size = float(rng.uniform(.13, .24))
        b.card("#F2EEC6", (x, y, soil+size*.3), size, size, "vines", turn=float(rng.uniform(0, 360)),
               pitch=float(rng.uniform(-70, -20)), spin=float(rng.uniform(-40, 40)))

    if p.step:
        # One tread up to the café terrace, between the bed and the stair.
        b.span(P.LIME_PALE, (half+.035, .25, -.2), (half+p.step, .66, .122), "stone")
        b.span(P.LIME_SHADE, (half+.035, .235, .085), (half+p.step, .25, .122), "stone")
    return b.asset()
