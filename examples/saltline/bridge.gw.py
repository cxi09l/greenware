"""The long white crossing on the far side of the strait: a deck on piers with one arch.

The origin is on the deck under the middle of the arch; the bridge runs along X.
"""
import numpy as np

from greenware import declare
from kit import Build

PARAMS = {"span": declare.number(96., 60., 160., unit="m"), "rise": declare.number(19., 8., 40., unit="m"),
          "length": declare.number(805., 400., 1200., unit="m")}
PALE, WARM = "#F1F5F9", "#FAEEDC"


def build(p):
    b = Build("bridge")
    span, rise, long = p.span, p.rise, p.length
    b.box(PALE, (0, 0, -.7), (long, 14, 1.7), "white")
    b.box(PALE, (0, -6.6, .76), (long+1, .7, .56), "far")
    gap = 31.
    for s in (-1, 1):
        x = span/2
        while x < long/2-6:
            b.box("#E4ECF4", (s*x, 0, -15.5), (2.3, 11, 27.8), "white")
            b.box(PALE, (s*x, 0, -2.6), (3.9, 12, 2.2), "white")
            for d in (-1, 1):
                b.rod(PALE, (s*x, -5.2, -6.5), (s*x+d*7, -5.2, -1.9), 1.0, "white", 6)
            x += gap
    t = np.linspace(0, 1, 25)
    heights = rise*(1-(2*t-1)**2)-.4
    for side in (-5.2, 5.2):
        arc = np.stack([span*(t-.5), np.full(25, side), heights], axis=-1)
        b.sweep(PALE, arc, 1.05, "white", 8)
        for i in range(2, 24, 2):
            b.rod(PALE, arc[i], (arc[i][0], side, 0), .39, "white", 5)
    for i in range(3, 23, 3):
        x = span*(t[i]-.5)
        b.rod(WARM, (x, -5.2, heights[i]), (x, 5.2, heights[i]), .44, "far", 6)
    return b.asset()
