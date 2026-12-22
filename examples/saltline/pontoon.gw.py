"""A marina finger: planked float, piles, gangway and the lines to its three berths.

The origin is on the water under the middle of the float; the quay is toward -Y.
"""
import numpy as np

import palette as P
from greenware import declare
from kit import Build
from layout import BERTH_OFFSET, BERTHS, FINGER_Y, QUAY, SEA
from maritime import bollard, cleat, life_ring

PARAMS = {"width": declare.number(3.7, 2., 6., unit="m"), "length": declare.number(29., 24., 34., unit="m"),
          "seed": 4}
BOAT = .85  # size of the boats moored here
ROPE = "#A27955"


def build(p):
    b = Build("pontoon")
    rng = np.random.default_rng(p.seed)
    half = p.width/2
    start, end = 243.-FINGER_Y-1.3, p.length/2
    b.box("#937259", (0, 0, .39), (p.width+.02, p.length, .5), "satin")
    plank = .33
    for i in range(int((end-start)/plank)):
        y = start+plank*(i+.5)
        b.box(("#B28A66", "#9A7358", "#A57E60")[int(rng.integers(3))], (0, y, .665), (p.width, plank-.016, .056),
              "stone")
        for s in (-1, 1):
            b.box("#604841", (s*(half-.07), y, .678), (.05, plank-.008, .05), "matte")
    pile = 4.9
    for i in range(6):
        y = start-.75+pile*i
        for s in (-1, 1):
            b.can(P.NAVY, (s*(half-.01), y, -.46), .115, 1.82, "satin", 8)
            b.can("#FBF6EB", (s*(half-.01), y, 1.08), .12, .33, "satin", 8)
            bollard(b, (s*(half-.47), y, .69), .345)
        b.box(P.STEEL, (0, y, .715), (p.width+.04, .13, .042), "satin")
    top, bottom = QUAY-SEA+.04, .72
    y0, y1 = 242.9-FINGER_Y, 248.2-FINGER_Y
    treads = 17
    for i in range(treads):
        t = i/(treads-1)
        b.box("#AA8561", (0, y0+(y1-y0)*t, top-(top-bottom)*t-.06), (1.62, .33, .055), "satin")
    for s in (-1, 1):
        a, c = np.array((s*.82, y0, top)), np.array((s*.82, y1, bottom))
        for h in (.47, .87):
            b.rod(P.SHIP_CREAM, a+(0, 0, h), c+(0, 0, h), .031, "satin", 6)
        for i in range(5):
            q = a+(c-a)*(i/4)
            b.rod(P.STEEL, q, q+(0, 0, .88), .029, "iron", 4)
        b.rod(P.STEEL, a-(0, 0, .02), c-(0, 0, .02), .05, "iron", 6)
    life_ring(b, (half-.07, 249.7-FINGER_Y, 1.24), .32, (1, 0, 0))
    step = 2.45
    for i in range(10):
        y = 245.8+i*step-FINGER_Y
        b.can(P.NAVY, (-half-.02, y, -.44), .09, 1.6, "satin", 6)
        if i:
            b.sweep("#D7C1A8", [(-half-.02, y-step, 1.05), (-half-.02, y-step/2, .96), (-half-.02, y, 1.05)],
                    .022, "satin", 5)
    for berth in BERTHS:
        for s in (-1, 1):
            shore = np.array((half-.14, berth-FINGER_Y+s*1.7, .82))
            aboard = np.array((BERTH_OFFSET-5.45*BOAT, berth-FINGER_Y+s*1.04*BOAT, 1.2*BOAT))
            cleat(b, shore)
            t = np.linspace(0, 1, 9)[:, None]
            line = shore+(aboard-shore)*t-np.array((0, 0, .16))*np.sin(np.pi*t)
            b.sweep(ROPE, line, .023, "satin", 5)
    return b.asset()
