"""The corner café: a lit bar under a blue blind, two storeys with balconies above.

The origin is on the pavement in the middle of the shop front, which faces -Y.
`bays` spells the ground floor from left to right: S shelves, O open bar, D door.
"""
import numpy as np

import palette as P
from arch import awning, counter, menu_board, pier, rail, shopfront
from greenware import declare
from kit import Build
from layout import CAFE_BALCONY, CAFE_WIDTH

PARAMS = {"width": declare.number(CAFE_WIDTH, 4.5, 8.5, unit="m"), "bays": "SOOOOOOD", "blind": "#43579A",
          "seed": 21}


def build(p):
    b = Build("cafe")
    rng = np.random.default_rng(p.seed)
    w = p.width
    inner = w-.56
    deck, front = .24, -CAFE_BALCONY[0]
    b.box("#C6A895", (0, .65, -.3), (w+.04, 7.1, .58), "stone")
    b.box(P.LIMESTONE, (0, 3.33, 3.0), (w-.06, 3.85, 6.0), "stone")
    b.box("#DEC0A8", (0, -.62, deck/2), (w-.1, 3.76, deck-.004), "stone")
    # Floor joints: boards of stone about 0.7 m wide.
    for i in range(1, int(w/.72)):
        b.box("#B29A8B", (-w/2+i*w/int(w/.72), -1.65, deck-.001), (.011, 1.66, .003), "stone")
    for y in (-1.32, -1.94):
        b.box("#B29A8B", (0, y, deck-.0006), (w-.2, .011, .003), "stone")

    with b.at(0, -.06, deck):
        shopfront(b, inner, rng, bays=p.bays, glazed=True)
        counter(b, inner-.08, rng, depth=1.02)
        for s in (-1, 1):
            menu_board(b, s*(inner/2-.36), -.17, 1.12, .4, .58)
    with b.at(-.1, -.08, 2.49):
        awning(b, inner-.34, .84, 1.14, p.blind)

    for s in (-1, 1):
        x = s*(w/2-.22)
        with b.at(x, .11, 0):
            pier(b, .45, 5.5, 1.04, rng)
        b.box(P.LIME_PALE, (x, -.56, 2.78), (.49, .92, .11), "stone")
        for k in range(3):
            b.box("#2F4C90", (x, -.95, 2.68+k*.27), (.52, .03, .14), "satin", roll=-32)

    # First floor balcony, its shop and blind.
    slab = 2.71
    b.box("#F5DAC2", (0, -front/2-.08, slab), (w-.47, front-.04+.16, .24), "stone")
    b.box(P.LIME_SHADE, (0, -front-.02, slab-.135), (w-.46, .064, .036), "stone")
    for i in range(1, 8):
        x = -w/2+.25+i*(w-.5)/8
        b.box(P.LIME_SHADE, (x, -front-.052, slab), (.009, .008, .2), "satin")
        b.orb("#66574F", (x+.09, -front-.06, slab), (.012, .006, .012), "iron", 6, 3)
    with b.at(0, -.04, slab+.1):
        shopfront(b, inner-.1, rng, height=2.2, bays="WWWDWWWW")
    with b.at(-.14, -.14, 4.24):
        awning(b, w-1.18, .68, 1.02, P.CANVAS_BLUE)
    rail(b, w-.6, CAFE_BALCONY[1]-slab-.14, bay=.76, gap=.152, at=(0, -front+.06, slab+.12))
    with b.at(0, .12, 4.98):
        pier(b, w-.46, 1.12, .98, rng, course=.56)
    b.box(P.LIME_PALE, (0, -.4, 6.14), (w-.32, 1.2, .12), "stone")
    return b.asset()
