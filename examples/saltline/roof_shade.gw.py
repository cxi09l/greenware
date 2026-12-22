"""A roof terrace under two tilted sailcloth shades, railed at the front.

The origin is the middle of the roof. The rail stands on the street side (-Y).
"""
import numpy as np

import palette as P
from arch import rail
from greenware import declare
from kit import Build, lin

PARAMS = {"width": declare.number(5.8, 3.5, 9., unit="m"), "depth": declare.number(4.6, 3., 7., unit="m"),
          "height": declare.number(2.15, 1.8, 3., unit="m"), "seed": 6}


def build(p):
    b = Build("roof_shade")
    rng = np.random.default_rng(p.seed)
    w, d, high = p.width, p.depth, p.height
    b.box(P.LIME_PALE, (0, 0, 0), (w, d, .14), "stone")
    px, py = w/2-.55, d/2-1.02
    for x in (-px, px):
        for y in (-py, py):
            b.can(P.INK, (x, y, 0), .04, high, "iron", 8)
            b.orb("#D89C5A", (x, y, high+.03), (.056, .056, .066), "brass", 10, 7)
    n = 13
    u, v = np.meshgrid(np.linspace(-1, 1, n), np.linspace(-1, 1, 9))
    for s in (-1, 1):
        half = w*.205
        cx = s*(half+.06)
        twist = rng.uniform(-.05, .05)
        # Higher at the middle of the roof, sagging between the four ties.
        z = high-.19-s*u*.17-.085*(1-u*u)*(1-v*v)+v*twist
        lattice = np.stack([cx+u*half, v*(py+.05), z], axis=-1)
        stripes = np.where((np.arange(n) % 4 < 2)[None, :, None], lin("#FFCE86"), lin("#F2B462"))
        b.grid(np.broadcast_to(stripes, (9, n, 3)).copy(), lattice, "sail")
        for k, edge in enumerate((lattice[0], lattice[-1])):
            b.sweep("#C98E4E", edge, .014, "sail", 4, caps=False)
        b.rod(P.INK, (s*px, -py, high-.06), (s*px, py, high-.06), .022, "iron", 6)
    for y in (-py, py):
        b.rod(P.TEAL, (-px, y, high-.1), (px, y, high-.1), .02, "iron", 6)
    rail(b, w, .84, bay=1.15, gap=.24, fine=False, at=(0, -d/2+.12, .08))
    return b.asset()
