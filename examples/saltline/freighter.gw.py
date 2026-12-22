"""A small container ship lying to the quay. Bow toward +X, the origin on the waterline amidships."""
import numpy as np

import palette as P
from arch import pick
from greenware import declare
from kit import Build
from maritime import SHIP, bollard, container, guard_rail, hull, life_ring

PARAMS = {"length": declare.number(68., 40., 100., unit="m"), "beam": declare.number(13.8, 9., 20., unit="m"),
          "freeboard": declare.number(4.4, 3., 7., unit="m"), "bays": declare.whole(7, 2, 9),
          "paint": "#2B3F5C", "seed": 123}


def build(p):
    b = Build("freighter")
    rng = np.random.default_rng(p.seed)
    L, W, F = p.length, p.beam, p.freeboard
    deck = hull(b, L, W, F, p.paint, SHIP, draught=.5)

    # Cargo on low hatch covers, five across.
    bay = L*.082
    first = -L*.245
    across = W*.166
    for i in range(p.bays):
        x = first+bay*i
        b.box("#566070", (x, 0, F+.17), (bay-.1, across*5+.2, .34), "satin")
        for j in range(5):
            y = (j-2)*across
            tiers = 1+int(rng.random()*2.6)
            for n in range(tiers):
                faces = [s for s in (-1, 1) if (j == (0 if s < 0 else 4)) or i == p.bays-1 or n == tiers-1]
                with b.at(x, y, F+.34+n*2.33):
                    container(b, pick(rng, P.CARGO), bay-.14, across-.08, 2.31, faces=faces, pitch=.62)

    aft = -L*.355
    house = W*.74
    b.box(P.SHIP_CREAM, (aft, 0, F+3.35), (6.6, house, 6.7), "matte")
    for z in (F+2.4, F+4.65, F+6.4):
        b.box(P.SHIP_WHITE, (aft+.2, 0, z), (7.9, house+1.3, .32), "matte")
        for s in (-1, 1):
            for i in range(6):
                b.box("#36507A", (aft-2.7+i*1.2, s*(house/2+.01), z-.9), (.72, .09, .66), "pane")
            rail_y = s*(house/2+.56)
            for i in range(9):
                b.rod(P.SHIP_WHITE, (aft-3.6+i*.98, rail_y, z+.16), (aft-3.6+i*.98, rail_y, z+1.0), .028, "satin", 4)
            b.rod(P.SHIP_WHITE, (aft-3.6, rail_y, z+1.0), (aft+4.24, rail_y, z+1.0), .04, "satin", 4)
        for i in range(7):
            b.box("#36507A", (aft+3.34, (i-3)*house/8, z-.9), (.05, .66, .6), "pane")
    # Wheelhouse with wings and a wraparound window.
    z, x = F+6.55, aft+2.
    b.box(P.SHIP_WHITE, (x, 0, z+.95), (3.5, W*.93, 1.9), "matte")
    b.box(P.INK, (x+.04, 0, z+1.14), (3.58, W*.94, .68), "pane")
    for i in range(12):
        b.box(P.SHIP_WHITE, (x+1.86, (i-5.5)*W*.077, z+1.14), (.05, .09, .72), "satin")
    b.box(P.SHIP_WHITE, (x, 0, z+1.99), (3.9, W*.96, .18), "satin")
    # Funnel with a band and two exhausts.
    fx = aft-2.7
    b.can(P.SIGNAL, (fx, 0, F+6.7), 1.45, 3.5, "satin", 20, top=1.3)
    b.can(P.OCHRE, (fx, 0, F+8.6), 1.45, .5, "satin", 20, top=1.425)
    b.can(P.INK, (fx, 0, F+10.2), 1.36, 1.0, "matte", 20, top=1.27)
    for y in (-.45, .45):
        b.can("#4A4652", (fx-.1, y, F+11.1), .2, .7, "iron", 8)
    # Signal mast with yards and radar.
    mx = x+.8
    b.can(P.SHIP_CREAM, (mx, 0, z+2.), .14, 6.1, "satin", 8, top=.09)
    for h, span in ((z+4.6, 5.4), (z+6.6, 3.0)):
        b.box(P.SHIP_WHITE, (mx, 0, h), (.14, span, .14), "satin")
    b.box(P.SHIP_CREAM, (mx, 0, z+5.6), (.34, 3.6, .16), "iron")
    b.orb("#F0813B", (mx, 0, z+8.2), .2, "lit", 8, 6)
    for s in (-1, 1):
        b.rod(P.SHIP_CREAM, (mx, 0, z+7.9), (mx-1.1, s*(house/2+.5), z+2.1), .045, "satin", 4)
        # Lifeboats in davits.
        boat = np.array((aft, s*(house/2+.9), F+3.55))
        b.orb("#F98041", boat, (2.55, .84, .62), "satin", 18, 10)
        b.box(P.SHIP_WHITE, boat+(0, s*.05, .55), (3.2, .9, .36), "matte")
        for i in range(4):
            b.box("#243B66", boat+(-1.2+i*.8, s*.5, .56), (.5, .05, .2), "pane")
        for dx in (-2.8, 2.8):
            b.sweep(P.SHIP_CREAM, [boat+(dx, -s*.55, -1.1), boat+(dx, -s*.35, .9), boat+(dx, s*.05, 1.25)], .09,
                    "satin", 6)

    # Forecastle: mast with stays, windlasses, anchors and chains.
    fore = L*.4
    dz = deck(fore)[1]
    b.can(P.SHIP_CREAM, (fore, 0, dz), .14, 6., "satin", 8, top=.08)
    b.box(P.SHIP_WHITE, (fore, 0, dz+4.5), (.14, W*.39, .14), "satin")
    for s in (-1, 1):
        b.rod("#7A6857", (fore, 0, dz+4.4), (L*.3, s*W*.3, F+.05), .055, "iron", 5)
        x = L*.345
        base = deck(x)[1]
        for y in (-.62, .62):
            b.box(P.NAVY, (x, s*1.9+y*.93, base+.6), (1.05, .15, 1.2), "satin")
        b.rod(P.STEEL, (x, s*1.9-.7, base+.8), (x, s*1.9+.7, base+.8), .42, "iron", 14)
        for k in range(7):
            b.hoop("#9C7A60", (x, s*1.9-.45+k*.15, base+.8), .43, .055, (0, 1, 0), "satin", 16, 5)
        tip = L*.437
        w, zz = deck(tip)
        b.sweep("#50545C", [(L*.365, s*1.9, deck(L*.365)[1]+.1), (tip, s*(w-.25), zz+.08)], .07, "iron", 6)
        at = np.array((L*.43, s*(deck(L*.43)[0]*.96+.05), deck(L*.43)[1]*.62))
        b.rod("#383D48", at+(0, 0, .75), at+(0, 0, -.55), .09, "iron", 8)
        b.sweep("#383D48", [at+(dx, 0, dzz) for dx, dzz in ((-.62, -.12), (-.34, -.56), (0, -.68), (.34, -.56),
                                                             (.62, -.12))], .085, "iron", 6)
    for x in (-L*.44, -L*.4, L*.31, L*.35, L*.39, L*.43):
        for s in (-1, 1):
            w, zz = deck(x)
            bollard(b, (x, s*max(w-.62, .4), zz), .62)
    guard_rail(b, deck, L*.29, L*.455, 1.0, 1.4, radius=.026)
    guard_rail(b, deck, -L*.465, -L*.28, 1.0, 1.45, radius=.026)
    guard_rail(b, deck, -L*.265, L*.27, .9, 2.3, radius=.032)
    # Fenders along the side, portholes aft, name boards and life rings.
    for i in range(9):
        x = -L*.34+i*L*.081
        for s in (-1, 1):
            w, zz = deck(x)
            b.box("#25364F", (x, s*(w*.965+.14), zz*.56), (2.4, .3, .3), "satin")
            for j in (-1, 0, 1):
                b.orb("#161F30", (x+j*.6, s*(w*.965+.3), zz*.54), (.15, .09, .15), "matte", 8, 5)
    for s in (-1, 1):
        for k in range(6):
            x = -L*.45+k*1.45
            w, zz = deck(x)
            b.orb("#AEC3DA", (x, s*(w*.985+.015), zz*.66), (.16, .04, .16), "pane", 10, 6)
        for x, size in ((-L*.13, 2.4), (L*.14, 2.4)):
            w, zz = deck(x)
            b.box("#E2B658", (x, s*(w*.975+.02), zz*.72), (size, .06, .2), "satin")
            b.box("#E2B658", (x, s*(w*.95+.02), zz*.55), (size*.55, .06, .11), "satin")
        x = -L*.46
        w, zz = deck(x)
        life_ring(b, (x, s*(w-.05), zz+.62), .34)
    x = -L*.48
    zz = deck(x)[1]
    b.can(P.SHIP_CREAM, (x, 0, zz), .06, 2.6, "satin", 6)
    b.box(P.SIGNAL, (x-.7, 0, zz+2.2), (1.3, .04, .7), "canvas")
    return b.asset()
