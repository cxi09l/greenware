"""The shop at the head of the stair, with a balcony over its blind.

The origin is on the landing in the middle of the shop front, which faces -Y.
"""
import numpy as np

import palette as P
from arch import awning, rail, shopfront
from greenware import declare
from kit import Build
from layout import UPPER_BALCONY

PARAMS = {"width": declare.number(6.1, 4.5, 8., unit="m"), "seed": 14}


def build(p):
    b = Build("upper_house")
    rng = np.random.default_rng(p.seed)
    w = p.width
    front = -UPPER_BALCONY[0]
    b.box(P.LIMESTONE, (0, 2.24, 1.14), (w+.16, 3.9, 2.96), "stone")
    shopfront(b, w-.18, rng)
    with b.at(.3, -.1, 2.33):
        awning(b, w-1.2, .66, .96)
    for s in (-1, 1):
        b.box(P.LIME_PALE, (s*(w/2-.14), -.3, 1.34), (.29, .68, 2.74), "stone")
    b.box(P.LIMESTONE, (0, -front/2+.2, 2.63), (w, front+.4, .28), "stone")
    b.box(P.LIME_SHADE, (0, -front-.09, 2.5), (w+.06, .07, .042), "stone")
    rail(b, w-.12, UPPER_BALCONY[1]-2.77, at=(0, -front, 2.77))
    return b.asset()
