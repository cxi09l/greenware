"""Trailing flowers and vines in a terracotta window box.

`mount` picks how it is held. "rail" hooks the box over a balcony rail, with
the origin on the rail's centre line. "box" stands it on a ledge. "bed" is the
growth alone, spilling from a planter's soil. `lush` 0 to 2 sets the detail.
"""
import numpy as np

from flora import BRACKET, cascade, trough
from greenware import declare
from kit import Build

PARAMS = {"size": declare.number(.7, .3, 1.4, unit="m"), "flowering": declare.toggle(True),
          "lush": declare.whole(1, 0, 2), "mount": declare.choice("rail", ["rail", "box", "bed"]), "seed": 4}


def build(p):
    b = Build("flowers")
    rng = np.random.default_rng(p.seed)
    s = p.size
    lift, out = 0., 0.
    if p.mount == "rail":
        for side in (-1, 1):
            x = side*.245*s
            b.box(BRACKET, (x, 0, .041), (.036, .16, .03), "iron")
            b.box(BRACKET, (x, .06, -.012), (.036, .026, .13), "iron")
            b.box(BRACKET, (x, -.064, -.08), (.036, .026, .26), "iron")
        lift, out = -.07, -(.07+.27*s)
    if p.mount != "bed":
        with b.at(0, out+.075*s, lift-.07*s):
            trough(b, s)
    cascade(b, s, rng, p.flowering, p.lush, anchor=(0, out, lift))
    return b.asset()
