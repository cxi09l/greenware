"""A limestone pot of yellow flowers over a ruff of leaves."""
import numpy as np

import palette as P
from flora import blossoms_upright
from greenware import declare
from kit import Build

PARAMS = {"radius": declare.number(.18, .1, .4, unit="m"), "stems": declare.whole(20, 6, 40), "seed": 12}


def build(p):
    b = Build("daffodils")
    rng = np.random.default_rng(p.seed)
    r = p.radius
    high = r*1.75
    b.can(P.LIME_PALE, (0, 0, 0), r*.92, high, "stone", 14, top=r)
    b.can("#FDF0DC", (0, 0, high-.02), r*1.09, .048, "stone", 14)
    b.can(P.TIMBER_DARK, (0, 0, high+.028), r*.97, .008, "matte", 14)
    for i in range(5):
        b.card("#FFEFBB", (0, 0, high+.21), r*2.5, r*2.7, "vines", turn=i*79, pitch=-12,
               spin=float(rng.uniform(-20, 20)))
    blossoms_upright(b, (0, 0, high+.02), rng, stems=p.stems, spread=r*1.05)
    return b.asset()
