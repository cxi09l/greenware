"""Overhead cables: a span between each pair of lamps, and a running line on short crossarms. World coordinates."""
import numpy as np

import palette as P
from greenware import declare
from kit import Build
from layout import LAMPS, lamp_spots

PARAMS = {"sag": declare.number(.06, 0., .4, unit="m"), "inset": declare.number(1.0, .4, 3., unit="m")}
CABLE = "#433A45"


def build(p):
    b = Build("wires")
    b.walkable = False
    crowns = {}
    for i, side, at, turn, kind, height, reach in lamp_spots():
        crowns.setdefault(i, []).append(np.array((at[0], at[1], at[2]+height*.955)))
    spans = [crowns[i] for i in sorted(crowns)]

    def hang(a, c, radius, drop, n=6):
        t = np.linspace(0, 1, n)[:, None]
        b.sweep(CABLE, a+(c-a)*t-np.array((0, 0, drop))*4*t*(1-t), radius, "iron", 4, caps=False)

    arms = []
    for i, (west, east) in enumerate(spans):
        hang(west, east, .006, p.sag*.5, 9)
        along = (east-west)/np.linalg.norm(east-west)
        hub = west+along*p.inset-(0, 0, p.sag*.35)
        ends = [hub+along*s*.17-(0, 0, .09) for s in (-1, 1)]
        arms.append(ends)
        if i < 6:
            b.rod("#6E4B3A", ends[0], ends[1], .02, "satin", 6)
            b.rod("#38506F", hub, hub-(0, 0, .09), .01, "iron", 5)
            for end in ends:
                b.can("#B9894F", end+(0, 0, .015), .022, .05, "brass", 8, top=.012)
                b.orb(P.NAVY, end+(0, 0, .085), (.019, .019, .022), "satin", 8, 5)
    for near, far in zip(arms, arms[1:]):
        for a, c in zip(near, far):
            hang(a+(0, 0, .08), c+(0, 0, .08), .0055, p.sag)
    # The line carries on up the hill behind the first pair of lamps.
    for a, c in zip(arms[0], arms[1]):
        hang(a+(0, 0, .08), a+(a-c)*.4+(0, 0, .2), .0055, p.sag)
    return b.asset()
