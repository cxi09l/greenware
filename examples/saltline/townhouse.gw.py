"""A terraced house stepping down the hill: a shop or a plain ground floor, balconies above.

The origin is on the pavement in the middle of the front, which faces -Y.
`roof` is "parapet", "open" for a roof that will carry a shade, or "none".
The ground floor is level while the street falls, so it stands on a stone plinth
with a short flight of steps cut into it at the door and a guard rail along the
top. Turn `stoop` off for a house on level ground, which needs neither.
"""
import numpy as np

import palette as P
from arch import awning, door_leaf, pick, rail, shopfront, window_storey
from greenware import declare
from kit import Build
from layout import GRADE, STOREY

PARAMS = {"width": declare.number(5.3, 3.5, 10., unit="m"), "floors": declare.whole(2, 1, 4),
          "shop": declare.toggle(True), "tint": declare.whole(0, 0, 4), "roof": "parapet", "stoop": declare.toggle(True),
          "seed": 40}
RISE, FLIGHT, LANDING = .19, 1.2, 1.05   # step height, depth of the flight, width of the notch


def build(p):
    b = Build("townhouse")
    rng = np.random.default_rng(p.seed+p.tint*7+p.floors)
    w = p.width
    stone = P.ASHLAR[p.tint]
    # Where the door is: the middle bay of a shop front, else the middle of the front.
    door = 0.
    if p.shop:
        bays = max(3, round((w-.66)/.66))
        door = -(w-.66)/2+(w-.66)/bays*(bays//2+.5)

    # Plinth, notched for the steps: solid to each side of the door and behind the flight.
    b.span(stone, (-w/2-.045, -.17, -2.54), (w/2+.045, 5.05, -.02), "far")
    b.span(P.LIME_PALE, (-w/2-.065, -.17, -.2), (w/2+.065, .73, 0), "stone")
    notch = LANDING if p.stoop else 0.
    for lo, hi in ((-w/2-.065, door-notch/2), (door+notch/2, w/2+.065)):
        b.span(P.LIME_PALE, (lo, -1.37, -.2), (hi, -.17, 0), "stone")
        b.span(stone, (lo+.02, -1.33, -2.54), (hi-.02, -.17, -.2), "stone")
        b.span(P.LIME_SHADE, (lo+.03, -1.345, -.27), (hi-.03, -1.33, -.2), "stone")
    # Enough risers to meet the pavement at the lowest the street can be at this door.
    risers = int(np.ceil((.13+GRADE*(w/2+abs(door)))/RISE))
    tread = FLIGHT/risers
    for i in range(risers if p.stoop else 0):
        y = -.17-tread*(i+1)
        top_i = -RISE*(i+1)
        b.span(pick(rng, P.ASHLAR), (door-LANDING/2, y, -2.), (door+LANDING/2, y+tread, top_i), "stone")
    top = STOREY*p.floors
    if p.shop:
        b.box(stone, (0, 2.64, STOREY/2), (w, 4.9, STOREY), "stone")
        with b.at(0, -.13, .04):
            shopfront(b, w-.66, rng)
        with b.at(-.1, -.14, 2.58):
            awning(b, w*float(rng.uniform(.72, .86)), float(rng.uniform(.55, .75)), float(rng.uniform(1., 1.18)),
                   pick(rng, P.CANVAS_BLUES))
        for s in (-1, 1):
            x = s*(w/2-.19)
            b.box(stone, (x, -.36, 1.4), (.39, 1.15, 2.86), "stone")
            for z, deep in ((.27, .13), (1.9, .1)):
                b.box(P.LIME_SHADE if z < 1 else P.LIME_PALE, (x, -.96, z), (.43, .1, deep), "stone")
    else:
        with b.at(door, -.06, .02):
            door_leaf(b, 0, .92)
    # A guard rail along the top of the plinth, open at the steps.
    for lo, hi in ((-w/2+.04, door-LANDING/2-.04), (door+LANDING/2+.04, w/2-.04)):
        if p.stoop and hi-lo > .5:
            rail(b, hi-lo, .75, bay=.9, gap=.17, fine=False, at=((lo+hi)/2, -1.28, 0))
    first = 1 if p.shop else 0
    for j in range(first, p.floors):
        with b.at(0, 0, j*STOREY):
            window_storey(b, w, stone, rng, STOREY, fine=p.shop, ground=not p.shop and j == 0)
        if p.shop or j == 0:
            with b.at(float(rng.uniform(-.1, .1)), -.09, j*STOREY+2.54):
                awning(b, w*.78, .62, 1.02, pick(rng, P.CANVAS_BLUES), fine=p.shop, flounce=.12)
    body = top-(STOREY if p.shop else 0)
    if body > 0:
        b.box(stone, (0, 2.9, top-body/2-.02), (w-.03, 4.6, body-.02), "stone")
    # The side walls: a base course, a band at each floor and a small high window pair.
    for s in (-1, 1):
        x = s*(w/2+.012)

        def panel(colour, y0, y1, z0, z1, mat, out=0.):
            face = [(x+s*out, y0, z0), (x+s*out, y1, z0), (x+s*out, y1, z1), (x+s*out, y0, z1)]
            b.polys(colour, [face if s > 0 else face[::-1]], mat)

        panel(P.LIME_SHADE, .5, 5.2, 0, .34, "stone", .016)
        for j in range(p.floors):
            z = j*STOREY
            panel(P.LIME_PALE, .5, 5.2, z+STOREY-.09, z+STOREY, "stone", .012)
            for y in (1.55, 3.55):
                panel(P.INK, y, y+.86, z+1.93, z+2.6, "matte", .004)
                panel(P.GLASS_SKY, y+.05, y+.81, z+1.98, z+2.55, "pane", .008)
                panel(P.TIMBER_DARK, y+.41, y+.45, z+1.98, z+2.55, "satin", .011)
                b.box(P.LIME_PALE, (x+s*.02, y+.43, z+1.91), (.07, 1., .055), "stone")
    # Rear windows look back up the hill.
    for j in range(p.floors):
        for s in (-1, 1):
            b.box("#567286", (s*w*.24, 5.23, j*STOREY+1.62), (w*.23, .06, 1.26), "pane")
            b.box(P.LIME_PALE, (s*w*.24, 5.27, j*STOREY+.96), (w*.28, .2, .1), "stone")
    b.box(P.LIME_PALE, (0, 2.6, top+.03), (w+.02, 4.7, .08), "stone")
    if p.roof == "parapet":
        b.box(stone, (0, -.19, top+.29), (w+.05, 1.68, .6), "stone")
        b.box(P.LIME_PALE, (0, -.15, top+.585), (w+.11, 1.82, .12), "stone")
        rail(b, w-.18, .68, bay=1.1, gap=.2 if p.shop else .42, fine=False, at=(0, -.96, top+.645))
    return b.asset()
