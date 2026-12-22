"""A harbour launch with a long saloon and a small bridge above. Bow toward +X, origin on the waterline."""
import numpy as np

import palette as P
from greenware import declare
from kit import Build
from maritime import Sized, cleat, guard_rail, hull, life_ring

PARAMS = {"hull": "#2A5C8E", "size": declare.number(.85, .5, 2.2), "length": declare.number(12., 8., 18., unit="m"),
          "beam": declare.number(3.5, 2.4, 5., unit="m")}
GLASS = "#35527C"


class Boat(Sized, Build):
    pass


def build(p):
    b = Boat("launch")
    b.size = p.size
    L, W = p.length, p.beam
    deck = hull(b, L, W, 1.1, p.hull)
    cx, long, wide = -L*.095, L*.4, W*.74
    z = 1.08
    # Saloon: white walls, a glass band with mullions, an overhanging roof.
    b.box(P.SHIP_WHITE, (cx, 0, z+.5), (long, wide, 1.), "satin")
    b.box(GLASS, (cx, 0, z+.74), (long-.1, wide+.03, .46), "pane")
    for i in range(6):
        b.box(P.SHIP_WHITE, (cx-long/2+.06+i*(long-.12)/5, 0, z+.74), (.1, wide+.06, .5), "satin")
    b.box(P.SHIP_CREAM, (cx, 0, z+1.06), (long+.24, wide+.22, .13), "satin")
    face = cx+long/2
    b.hexa(P.SHIP_WHITE, [(face, -wide/2, z), (face+.7, -wide*.4, z), (face+.7, wide*.4, z), (face, wide/2, z)],
           [(face, -wide/2, z+1.), (face+.2, -wide*.4, z+1.), (face+.2, wide*.4, z+1.), (face, wide/2, z+1.)],
           "satin")
    b.box(GLASS, (face+.47, 0, z+.6), (.05, wide*.64, .46), "pane", roll=-26)
    # Bridge.
    bx, bl, bw = cx+.4, long*.56, wide*.82
    b.box(P.SHIP_CREAM, (bx, 0, z+1.63), (bl, bw, 1.02), "matte")
    b.box(GLASS, (bx+.03, 0, z+1.86), (bl+.05, bw+.05, .4), "pane")
    for i in range(4):
        b.box(P.SHIP_CREAM, (bx-bl/2+.05+i*(bl-.1)/3, 0, z+1.86), (.09, bw+.08, .44), "matte")
    b.box(p.hull, (bx, 0, z+2.2), (bl+.25, bw+.22, .13), "satin")
    b.can(P.SHIP_WHITE, (bx, 0, z+2.26), .036, 2.6, "satin", 8, top=.022)
    b.box(P.SHIP_WHITE, (bx, 0, z+3.45), (.07, 1.4, .07), "satin")
    b.orb("#FFD9A0", (bx, 0, z+4.9), .06, "lit", 8, 5)
    b.can(P.STEEL, (-L*.29, W*.28, 2.2), .022, 1., "iron", 6)
    b.box(P.SIGNAL, (-L*.29-.18, W*.28, 3.06), (.36, .02, .22), "canvas")
    guard_rail(b, deck, -L*.45, L*.39, .55, .9, inset=.1, radius=.018)
    for s in (-1, 1):
        for x in (-L*.19, -L*.02, L*.14):
            w, zz = deck(x)
            b.hoop("#AEB4AC", (x, s*(w+.01), zz*.6), .14, .03, (0, s, 0), "iron", 14, 5)
            b.orb(P.NAVY, (x, s*(w-.02), zz*.6), (.11, .05, .11), "pane", 10, 6)
        for x in (-L*.15, L*.19):
            w, zz = deck(x)
            b.can("#E7E2D8", (x, s*(w+.13), zz*.42), .11, .5, "satin", 10)
            b.can(P.NAVY, (x, s*(w+.13), zz*.42+.5), .08, .09, "iron", 8)
            b.rod("#E3DCCB", (x, s*(w+.12), zz*.42+.58), (x, s*(w-.1), zz+.52), .016, "satin", 4)
        b.box("#8D674D", (-L*.06, s*W*.49, 1.07), (L*.48, .06, .06), "satin")
        life_ring(b, (cx-long*.3, s*(wide/2+.06), z+.48), .24, (0, -s, 0))
        cleat(b, (-L*.454, s*1.04, 1.19))
    for k in range(3):
        b.box("#906F5C", (cx-.6+k*.5, 0, z+1.18), (.14, wide*.5, .09), "satin")
    return b.asset()
