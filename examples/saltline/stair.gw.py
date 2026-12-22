"""The broad stair beside the café, with its cheek walls, handrails and the landing it reaches.

The origin is the middle of the foot of the first step. It climbs toward +Y and
drifts toward -X to the landing.
"""
import numpy as np

import palette as P
from arch import pick, rail
from greenware import declare
from kit import Build
from layout import STAIR, STAIR_EXIT, fall

PARAMS = {"steps": declare.whole(14, 8, 22), "width": declare.number(2.16, 1.4, 3.2, unit="m"), "seed": 32}


def build(p):
    b = Build("stair")
    rng = np.random.default_rng(p.seed)
    n, width = p.steps, p.width
    run = np.array(STAIR_EXIT, float)-STAIR
    rise, tread = run[2]/n, run[1]/n
    cheek = .28

    def along(t):
        return run*(t/n)

    for i in range(n):
        x, y, z = along(i+.5)
        foot = fall(y+STAIR[1])-.3-STAIR[2]
        top = z+rise/2
        b.box(pick(rng, P.ASHLAR), (x, y, (foot+top)/2), (width, tread+.008, top-foot), "stone")
        b.box(P.LIME_PALE, (x, y-tread/2, top-.016), (width+.016, .042, .042), "stone")
        for s in (-1, 1):
            u = x+s*(width+cheek)/2
            high = top+.4
            b.box(P.LIMESTONE if i % 2 else "#DDC3B2", (u, y, (foot+high)/2), (cheek, tread+.006, high-foot), "stone")
            b.box(P.LIME_PALE, (u, y, high+.042), (cheek+.03, tread+.026, .084), "stone")
        if i % 2 == 0:
            b.can(P.TEAL, (x, y, z), .021, .8, "satin", 8)
    # A single iron rail up the middle and a stone one along each cheek.
    b.rod("#7D99A6", along(.45)+(0, 0, .8), along(n+.1)+(0, 0, .8), .036, "satin", 12)
    for s in (-1, 1):
        offset = np.array((s*(width+cheek)/2, 0, .57))
        a, c = along(.2)+offset, along(n)+offset
        b.rod("#D6D0CB", a, c, .06, "stone", 14)
        for end in (a, c):
            b.orb("#D6D0CB", end, .06, "stone", 12, 7)

    ex, ey, ez = run
    for k in range(3):
        b.box(pick(rng, P.ASHLAR), (ex+width/2+.11, ey+.43+.82*k, ez-.8), (.34, .815, 2.9), "stone")
    # The landing and the block that carries it.
    cx, cy = -4.-STAIR[0], 8.18-STAIR[1]
    b.box(P.LIMESTONE, (cx, cy, ez-1.9), (4.3, 3.42, 3.75), "stone")

    def opening(at, turn, width, height, door=False):
        """A framed window or door on a wall facing -Y after `turn`."""
        with b.at(*at, turn=turn):
            b.box(P.LIME_PALE, (0, -.02, height/2), (width+.18, .06, height+.18), "stone")
            b.box(P.INK, (0, -.055, height/2), (width, .02, height), "matte")
            if door:
                b.box(P.TIMBER_DARK, (0, -.07, height/2), (width-.08, .02, height-.06), "satin")
                b.box(P.BRASS_PALE, (width*.28, -.09, height*.47), (.03, .03, .24), "brass")
                b.box(P.LIME_PALE, (0, -.16, .03), (width+.34, .34, .09), "stone")
            else:
                b.box(P.GLASS_SKY, (0, -.068, height/2), (width-.08, .012, height-.08), "pane")
                for u in (-width/6, width/6):
                    b.box(P.TIMBER_DARK, (u, -.076, height/2), (.03, .012, height-.08), "satin")
                b.box(P.LIME_PALE, (0, -.08, -.1), (width+.3, .2, .08), "stone")

    # Downhill face: a door at the level of the pavement below, a window beside it.
    north = cy+1.71
    door_z = fall(north+STAIR[1]+.3)-STAIR[2]
    opening((cx-.75, north, door_z-.02), 180, .96, 2.05, door=True)
    opening((cx+.95, north, door_z+.95), 180, 1.1, 1.15)
    # Street face: two small windows and the same base and band.
    east = cx+2.15
    for y in (cy-.55, cy+.85):
        opening((east, y, ez-1.35), 90, .72, .85)
    b.box(P.LIME_PALE, (cx, north+.02, ez-.42), (4.34, .06, .12), "stone")
    b.box(P.LIME_PALE, (east+.02, cy, ez-.42), (.06, 3.42, .12), "stone")
    b.box(P.LIME_PALE, (cx, cy, ez-.075), (4.35, 3.5, .15), "stone")
    b.box(P.LIME_PALE, (-5.3-STAIR[0], 7.9-STAIR[1], ez+.08), (.82, 2.6, .17), "stone")
    rail(b, 3.45, .86, at=(-3.65-STAIR[0], 9.82-STAIR[1], ez+.02))
    b.box(P.TERRACOTTA_LIGHT, (-3.5-STAIR[0], 8.7-STAIR[1], ez+.085), (.68, .68, .17), "stone")
    return b.asset()
