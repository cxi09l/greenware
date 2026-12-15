"""Timber trail shelter with a covered entrance. Origin at the centre of the foundation."""
from math import atan2, degrees, hypot

from greenware import Asset, box, cylinder, loft

PARAMS = {"paint": "#ae472a"}


def build(p):
    a = Asset("refuge")
    for name, color in dict(stone="#626266", pine="#ba7945", cladding=p.paint,
                            eave="#f4d296", roof="#334153", glass="#73bdc7", door="#26414a").items():
        a.material(name, base_color=color, roughness=.23 if name == "glass" else .76)

    def board(name, size, centre, material, turn=0):
        a.part(box(*size), at=centre, group=name, material=material, turn=(0, turn, 0))

    board("footing", (4.9, 3.85, .34), (0, 0, .17), "stone")
    board("walls", (4.72, 3.72, 2.58), (0, 0, 1.59), "cladding")
    for s in (-1, 1):
        for y in (-1.89, 1.89):
            board("corner", (.16, .16, 2.7), (s*2.32, y, 1.59), "pine")
        for k in range(10):
            board("clapboard", (.09, 3.68, .042), (s*2.36, 0, .49+k*.24), "pine")
    # Timber gables and a standing-seam roof.
    a.part(loft([[(-2.38, 0), (2.38, 0), (0, 1.46)]] * 2, length=3.76, axis="-y"),
           at=(0, 1.88, 2.84), group="gable", material="pine")
    w, rise = 2.85, 1.75
    for s in (-1, 1):
        angle = s*degrees(atan2(rise, w))
        length = hypot(w, rise)
        board("roof", (length, 4.8, .18), (s*w/2, -.24, 4.4 - rise/2), "roof", angle)
        for k in range(12):
            board("seams", (length, .035, .05), (s*w/2, -2.52+k*.415, 4.52-rise/2), "roof", angle)
        board("fascia", (length+.09, .125, .22), (s*w/2, -2.64, 4.36-rise/2), "eave", angle)
        x = s*1.42
        board("trim", (1.25, .105, 1.32), (x, -1.88, 1.64), "eave")
        board("windows", (1.09, .055, 1.16), (x, -1.958, 1.64), "glass")
        board("mullion", (.06, .07, 1.21), (x, -1.991, 1.64), "eave")
        board("mullion", (1.14, .07, .06), (x, -1.991, 1.65), "eave")
    board("trim", (1.18, .11, 2.16), (0, -1.88, 1.42), "eave")
    board("entry", (1.0, .09, 2.06), (0, -1.97, 1.37), "door")
    board("entry_light", (.7, .05, .54), (0, -2.025, 1.94), "glass")
    board("step", (2., .8, .17), (0, -2.325, .085), "pine")
    board("step", (1.8, .47, .17), (0, -2.16, .255), "pine")
    a.part(cylinder(.16, 1.6, sides=10), at=(-1.6, .55, 3.04), group="flue", material="door")
    board("cap", (.47, .47, .11), (-1.6, .55, 4.67), "roof")
    return a
