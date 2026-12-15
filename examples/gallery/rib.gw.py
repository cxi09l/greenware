"""A gilt transverse rib on the soffit, with its matching weather cap above."""
from math import pi, sin, cos

import numpy as np
from atelier import Atelier, Y, Z, X
from tides import SPRING


def geometry():
    s = Atelier()
    center = (0, 0, SPRING)
    s.band("limestone", center, 8.794, 9.081, .796, div=44)
    s.band("lapis", center, 8.707, 8.8, .599, div=44)
    for side in (-1, 1):
        s.band("gilt", (0, .36*side, SPRING), 8.654, 8.814, .132, div=44)
        s.band("gilt", (0, .448*side, SPRING), 8.788, 8.937, .111, div=44)
    for i in range(31):
        a = pi*((i+.5)/31-.5)
        radial = np.array([sin(a), 0., cos(a)])
        tangent = np.array([cos(a), 0., -sin(a)])
        face = s.local(center + radial*8.696, axes=(tangent, radial, -Y))
        if i % 2 == 1:
            face.corona((0, 0, 0), .25, rays=8)
        else:
            face.gem("gilt", (0, 0, 0), .28, .171, .105, 4)
    # A standing seam carries the rib out over the west and east cornices.
    s.band("patina", center, 9.405, 9.68, .295, div=48)
    s.band("bronze", center, 9.637, 9.736, .16, div=48)
    s.join_plane(2, SPRING)  # transverse seat on the cornice
    return s


def build(p):
    return geometry().finish("rib")
