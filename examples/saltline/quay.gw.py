"""The harbour works: the shore quay at the foot of the street, the long apron and the cargo pier.

World coordinates. Place it at the origin.
"""
import numpy as np

import palette as P
from arch import pick
from kit import Build
from layout import APRON, FINGERS, PIER, QUAY, SHORE
from maritime import bollard

PARAMS = {"seed": 51}


def crate(b, at, colour):
    """A slatted crate: a box held in darker corner posts and rails."""
    x, y, z = at
    b.box(colour, (x, y, z+.37), (.9, .72, .68), "matte")
    for u in (-.45, .45):
        for v in (-.36, .36):
            b.box("#6B503F", (x+u, y+v, z+.37), (.07, .07, .74), "matte")
    for h in (.06, .68):
        for v in (-.365, .365):
            b.box("#6B503F", (x, y+v, z+h), (.9, .03, .08), "matte")


def build(p):
    b = Build("quay")
    rng = np.random.default_rng(p.seed)
    Z = QUAY
    for (x0, y0, x1, y1), colour in ((SHORE, "#ABA9A6"), (APRON, "#B5ABAD"), (PIER, "#BFB1A5")):
        b.span(colour, (x0, y0, Z-5.6), (x1, y1, Z-.02), "far")

    # Cargo pier: paving, coping, crane rails, bollards, tyres and light masts.
    x0, y0, x1, y1 = PIER
    bays = int((x1-x0)/4.8)
    wide = (x1-x0)/bays
    b.span("#788799", (x0, y0-.28, Z-1.9), (x1, y0, Z-1.3), "far")
    for i in range(bays):
        x = x0+wide*(i+.5)
        b.box(P.QUAY_STONE[i % 2], (x, (y0+y1)/2, Z+.018), (wide-.05, y1-y0-.04, .048), "stone")
        b.box("#46586A", (x, y0-.06, Z-.2), (wide-.07, .2, .38), "satin")
        b.box("#FFDD87" if i % 2 else "#E1B865", (x, y0+.8, Z+.047), (wide*.8, .17, .02), "satin")
        for y in (y0+1.9, y1-7.3):
            b.box(P.STEEL, (x, y, Z+.12), (wide+.01, .24, .14), "iron")
        if i % 2:
            bollard(b, (x, y0+.68, Z+.04))
            b.hoop("#232C39", (x, y0-.34, Z-1.), .54, .095, (0, -1, 0), "iron", 18, 6)
    for x in np.arange(x0+2., x1, 3.4):
        b.box(P.SHIP_NAVY, (x, y0-.36, Z-.75), (.44, .2, 1.9), "satin")
    for x in np.linspace(x0+5., x1-4., 6):
        b.can(P.NAVY, (x, y1-2.6, Z), .135, 8.1, "iron", 10, top=.095)
        b.box(P.NAVY, (x, y1-2.6, Z+8.), (2.4, .2, .13), "iron")
        for s in (-1, 1):
            b.box(P.SHIP_CREAM, (x+s*.77, y1-2.78, Z+8.05), (.72, .17, .42), "satin")

    # Long apron: slabs, bay lines, fender piles.
    x0, y0, x1, y1 = APRON
    count = int((PIER[1]-y0-4)/6.)
    step = (PIER[1]-y0-4)/count
    for j in range(count):
        y = y0+4+step*(j+.5)
        b.box(P.QUAY_STONE[1-j % 2], ((x0+x1)/2, y, Z+.066), (x1-x0-.3, step-.12, .15), "stone")
        for x in (x0+6.5, x0+19.5, x0+26.5):
            b.box("#FFCB74", (x, y, Z+.157), (.2, step*.6, .026), "satin")
        b.can("#57626D", (x1+.38, y, Z-2.), .39, 2.36, "iron", 10)

    # The square at the foot of the street: joints between big paving slabs.
    y0, y1 = SHORE[1]+10., SHORE[1]+39.
    for x in np.arange(-31.2, 31.3, 2.6):
        b.span("#8F8C8D", (x-.018, y0, Z-.03), (x+.018, y1, Z-.012), "stone")
    for y in np.arange(y0, y1+.1, 2.9):
        b.span("#8F8C8D", (-31.2, y-.018, Z-.03), (31.2, y+.018, Z-.013), "stone")

    # Shore edge: paving, railing with gaps for the gangways, benches and bollards.
    edge = SHORE[1]+41.8
    flag = 2.45
    for i in range(int(248/flag)):
        x = -124+flag*(i+.5)
        b.box(P.QUAY_STONE[i % 2], (x, edge-1.14, Z+.008), (flag-.012, 2.34, .05), "stone")
    posts = np.arange(-123., 123., 2.4)
    for i, x in enumerate(posts):
        if any(abs(x-g) < 2.6 for g in FINGERS):
            continue
        b.can(P.NAVY, (x, edge-.18, Z), .048, .98, "iron", 8)
        if i+1 < len(posts) and not any(abs(posts[i+1]-g) < 2.6 for g in FINGERS):
            for h in (.5, .93):
                b.box(P.NAVY, (x+1.2, edge-.18, Z+h), (2.4, .045, .045), "iron")
    for i in range(-19, 20):
        x = i*7.6+2.5
        if any(abs(x-g) < 3 for g in FINGERS) or APRON[0]-2 < x < APRON[2]+1:
            continue
        bollard(b, (x, edge-1.15, Z+.03), .5)
        b.box(P.SHIP_NAVY, (x+3.1, edge+.12, Z-1.2), (.38, .34, 2.2), "satin")
        if i % 3 == 0:
            y = edge-7.
            b.box("#8A6B54", (x+1.5, y, Z+.45), (2., .55, .1), "satin")
            b.box("#8A6B54", (x+1.5, y-.3, Z+.78), (2., .07, .34), "satin")
            for u in (-.8, .8):
                b.box(P.NAVY, (x+1.5+u, y, Z+.2), (.09, .5, .42), "iron")
    # Freight waiting to go aboard: small stacks of timber crates back from the edge.
    for group in range(16):
        x = -112+group*14.6+float(rng.uniform(-2., 2.))
        if APRON[0]-2 < x < APRON[2]+2 or abs(x) < 34 or any(abs(x-g) < 3 for g in FINGERS):
            continue
        y = float(rng.uniform(232, 235))
        for dx, dy, level in ((0, 0, 0), (1.02, .06, 0), (.46, .02, 1))[:int(rng.integers(1, 4))]:
            crate(b, (x+dx, y+dy, Z+level*.74), pick(rng, ("#A9805C", "#8E6D56", "#B89472")))
    return b.asset()
