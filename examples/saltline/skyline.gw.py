"""The distant shore: waterfront blocks and, on the hill behind them, the towers of the old quarter.

The origin is on the water. It faces -Y and spans about two kilometres.
"""
import numpy as np

from arch import pick
from greenware import declare
from kit import Build

PARAMS = {"spread": declare.number(2000., 800., 3000., unit="m"), "spires": declare.number(310., 80., 420., unit="m"),
          "seed": 97}
FRONT = ("#7397C4", "#C8CACF", "#FDEBEA", "#517FA3")
TOWERS = ("#376295", "#4C6296", "#8CAACE", "#DFD5D1", "#7594BB")
HILL_X = 205.


def build(p):
    b = Build("skyline")
    rng = np.random.default_rng(p.seed)

    def crest(x):
        """Height of the hill the site draws in front of the towers."""
        return 14+138*np.exp(-((x-HILL_X-10)/230.)**2)

    count = int(p.spread/7.3)
    for i in range(count):
        x = -p.spread/2+i*7.3+rng.uniform(-1.6, 1.6)
        shore = 20*np.sin(x*.009)+rng.uniform(0, 14)
        for j in range(3):
            h = 6+rng.random()*(15+11*np.sin(x*.041)**2)
            b.box(pick(rng, FRONT), (x+3.1*j, -shore-rng.uniform(22, 52), h/2), (3+3*rng.random(), 5, h), "far")
        if rng.random() > .42:
            b.box("#E2DACD", (x, -shore-13, 11.5), (9, 13, 23), "far")
    # A cluster of lesser towers along the crest.
    for i in range(70):
        x = HILL_X+float(rng.normal(0, 62))
        h = crest(x)+6+rng.random()**2*44*np.exp(-((x-HILL_X)/90.)**2)
        y = float(rng.uniform(150, 250))
        b.box(pick(rng, TOWERS), (x, y, h/2), (2.6+4*rng.random(), 6, h), "far")
        if i % 5 == 0:
            b.can("#A9CCDD", (x, y, h), .7, 9, "far", 5, top=.25)
    tall = p.spires
    for dx, share, tone in ((-12, 1., "#B7CBE6"), (2, .8, "#6F91B1"), (-31, .72, "#6F91B1"), (41, .76, "#6F91B1")):
        x, h = HILL_X+dx, tall*share
        b.box(tone, (x, 130, h*.45), (9.5, 11, h*.9), "far")
        b.box("#567BA3", (x-3.1, 124.3, h*.45), (1.5, .6, h*.9), "far")
        b.can(tone, (x, 130, h*.82), 3.7, h*.17, "far", 8, top=2.2)
        b.can("#DAE4EF", (x, 130, h*.97), .85, h*.13, "far", 5, top=.15)
    return b.asset()
