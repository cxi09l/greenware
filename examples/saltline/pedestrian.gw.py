"""A passer-by caught mid-stride, facing -Y. `kind` 0 to 3 picks the clothes and what they carry."""
import numpy as np

import palette as P
from figures import person
from greenware import declare
from kit import Build

PARAMS = {"kind": declare.whole(0, 0, 3), "height": declare.number(1.68, 1.4, 1.95, unit="m")}
# shirt, trousers, shoes, skin, hair, bag, hair style, stride, arms, relative height
WARDROBE = (
    ("#D9DCD8", "#38435A", "#40373B", "#C58362", "#2C2533", "#8E6148", "short", .6, ("swing_front", "hold"), 1.02),
    ("#6E97B2", "#413A54", "#274054", "#DEA67E", "#77502F", "#F5C98C", "long", .5, ("swing_back", "hold"), .95),
    ("#A0684F", "#242F45", "#66442F", "#9F6448", "#1F2333", "#384679", "short", .75, ("swing_back", "strap"), 1.05),
    ("#5A847D", "#7A6757", "#3B3F46", "#EAB992", "#46322C", "#83664A", "hat", .45, ("swing_front", "swing_back"), .94))


def build(p):
    b = Build("pedestrian")
    shirt, legs, shoes, skin, hair, bag, style, stride, arms, scale = WARDROBE[int(p.kind)]
    height = p.height*scale
    b.disc("#221A37", (0, 0, .025), .3, .38)
    u, hands = person(b, height, shirt, legs, skin, hair, shoes, stride, arms, style,
                      turn=(int(p.kind)-1.5)*13, skirt=p.kind == 3)
    if arms[1] == "hold":
        at = hands[1]+(0, -.02, -.2)
        b.box(bag, at, (.11, .27, .23), "satin", turn=6)
        for d in (-.08, .08):
            b.rod(P.TIMBER, hands[1], at+(0, d, .115), .009, "satin", 4)
    if arms[1] == "strap":
        b.box(bag, (0, 2.62*u*.3, 5.2*u), (1.2*u, .56*u, 1.56*u), "satin", pitch=4)
        b.box("#444659", (0, 1.06*u, 4.9*u), (.9*u, .2*u, .66*u), "matte")
        b.orb(bag, (0, .74*u, 5.96*u), (.6*u, .3*u, .22*u), "satin", 8, 4)
        for s in (-1, 1):
            b.sweep(bag, [(s*.48*u, -.5*u, 5.0*u), (s*.56*u, -.34*u, 6.02*u), (s*.54*u, .42*u, 5.96*u)],
                    .07*u, "satin", 5)
    else:
        for s in (-1, 1):
            b.rod("#E4DFCB", (0, -.55*u, 5.8*u), (s*.32*u, -.34*u, 6.24*u), .035*u, "matte", 4)
    b.box(P.TIMBER_DARK, (0, -.44*u, 4.02*u), (1.0*u, .06*u, .14*u), "satin")
    return b.asset()
