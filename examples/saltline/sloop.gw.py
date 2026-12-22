"""A cruising sloop under mainsail and jib. Bow toward +X, origin on the waterline."""
import numpy as np

import palette as P
from greenware import declare
from kit import Build, lin, mixed
from maritime import Sized, cleat, guard_rail, hull, life_ring

PARAMS = {"hull": "#40658F", "size": declare.number(.85, .5, 2.2), "length": declare.number(12., 8., 18., unit="m"),
          "mast": declare.number(11., 8., 16., unit="m")}
GLASS = "#35527C"


class Boat(Sized, Build):
    pass


def sail(b, tack, clew, head, belly, accent=None, panels=8, cols=9):
    """A triangle of canvas in seamed panels, filled by the wind toward +Y."""
    tack, clew, head = (np.array(v, float) for v in (tack, clew, head))
    u = np.linspace(0, 1, cols)[:, None]

    def cloth(t):
        line = tack+(clew-tack)*u+(head-(tack+(clew-tack)*u))*min(t, .985)
        line[:, 1] += belly*np.sin(u[:, 0]*np.pi)*(1-t)
        return line

    for i in range(panels):
        low, high = cloth(i/panels), cloth((i+1)/panels)
        colour = accent if accent and i == 2 else ("#FFFBF4" if i % 2 else "#F3E9D9")
        b.grid(np.broadcast_to(lin(colour), (2, cols, 3)).copy(), np.stack([low, high]), "canvas")
        if i:
            b.sweep("#B9B2AC", low+(0, -.012, 0), .011, "satin", 3, caps=False)
    b.sweep("#896952", [tack, head], .018, "satin", 4)
    b.sweep("#AC8E76", cloth(0), .022, "satin", 4)


def build(p):
    b = Boat("sloop")
    b.size = p.size
    L, high = p.length, p.mast
    W = L*.29
    deck = hull(b, L, W, 1.1, p.hull, draught=.46)
    cx, long, wide, z = -L*.1, L*.38, W*.72, 1.07
    b.box(P.SHIP_WHITE, (cx, 0, z+.47), (long, wide, .94), "satin")
    b.box(GLASS, (cx, 0, z+.7), (long-.12, wide+.03, .35), "pane")
    for i in range(5):
        b.box(P.SHIP_WHITE, (cx-long/2+.07+i*(long-.14)/4, 0, z+.7), (.12, wide+.06, .4), "satin")
    b.box(P.SHIP_CREAM, (cx, 0, z+1.0), (long+.24, wide+.2, .12), "satin")
    for k in range(3):
        b.box("#8D6B55", (cx-.5+k*.65, 0, z+1.1), (.15, wide*.48, .085), "satin")
    mx = L*.012
    foot = z+.12
    b.can(P.SHIP_WHITE, (mx, 0, foot), .075, high, "iron", 10, top=.045)
    b.can(P.SHIP_CREAM, (mx, 0, foot+high), .05, .2, "brass", 6)
    boom = foot+1.52
    b.rod(P.SHIP_CREAM, (mx, 0, boom), (-L*.33, .2, boom), .06, "satin", 8)
    truck = foot+high-.08
    b.rod(P.INK, (mx, 0, truck), (L*.47, 0, 1.45), .024, "iron", 4)
    b.rod(P.INK, (mx, 0, truck-.05), (-L*.465, 0, 1.2), .024, "iron", 4)
    spreader = foot+high*.6
    for s in (-1, 1):
        b.rod("#647083", (mx, s*.86, spreader), (mx+.03, s*W*.45, 1.16), .015, "iron", 4)
        b.rod("#647083", (mx, s*.86, spreader), (mx, 0, truck-.2), .015, "iron", 4)
        b.rod("#B5C0C8", (mx, 0, spreader), (mx, s*.86, spreader), .034, "satin", 6)
    sail(b, (mx-.09, .06, boom+.13), (-L*.322, .2, boom+.13), (mx-.1, .06, truck-.22), .62, p.hull)
    sail(b, (mx+.19, .08, 1.75), (L*.382, .08, 1.62), (mx+.13, .09, foot+high*.83), .55)
    guard_rail(b, deck, -L*.445, L*.39, .52, .92, inset=.1, radius=.017)
    for s in (-1, 1):
        for x in (-L*.19, -L*.02, L*.14):
            w, zz = deck(x)
            b.orb(P.NAVY, (x, s*(w-.02), zz*.6), (.11, .05, .11), "pane", 10, 6)
            b.hoop("#AEB4AC", (x, s*(w+.01), zz*.6), .14, .03, (0, s, 0), "iron", 14, 5)
        b.box("#8D674D", (-L*.06, s*W*.49, 1.07), (L*.48, .06, .06), "satin")
        life_ring(b, (cx-long*.3, s*(wide/2+.06), z+.46), .23, (0, -s, 0))
        cleat(b, (-L*.454, s*1.04, 1.19))
    b.box(mixed(p.hull, "#0F1F30", .4), (-L*.492, 0, .25), (.5, .09, .9), "satin")
    b.sweep("#8D674D", [(-L*.483, 0, .7), (-L*.462, 0, 1.36), (-L*.375, 0, 1.5)], .04, "satin", 6)
    return b.asset()
