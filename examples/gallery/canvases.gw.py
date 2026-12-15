"""Paintings stretched into mitred gilt frames and recesses in the side aisles."""
from math import cos, sin, pi
import numpy as np
from atelier import Atelier, X, Y, Z
from tides import PICTURES


def rim(s, role, start, end, y0, y1, tone=1):
    """Four mitred lengths cut to meet at exactly the same corner points."""
    p = np.array([[-1, 0, -1], [1, 0, -1], [1, 0, 1], [-1, 0, 1]])
    a = p * (2.4+start, 1, 1.6+start) + Y*y0
    b = p * (2.4+end, 1, 1.6+end) + Y*y1
    s.strip(role, b, a, tone)


def canvas(s, role):
    s.box("bronze", (0, .133, 0), (5.439, .147, 3.839), bevel=.026)
    s.panel(role, (0, 0, 0), 4.8, 3.2)
    for mat, a, b, inner, outer in (
        ("gilt", .0, .049, 0., -.082), ("gold", .049, .077, -.082, -.089),
        ("bronze", .077, .098, -.089, -.053), ("bronze", .098, .185, -.053, -.042),
        ("gilt", .185, .238, -.042, -.129), ("gilt", .238, .293, -.129, -.16),
        ("gold", .293, .324, -.16, -.155), ("bronze", .324, .351, -.155, -.062),
        ("bronze", .351, .345, -.062, .164),
    ):
        rim(s, mat, a, b, inner, outer)
    for side in (-1, 1):
        face = s.local(axes=(side*X, Y, Z))
        for flip in (-1, 1):
            rose = face.local((2.605, -.163, 1.803*flip))
            rose.gem("bronze", (0, .041, 0), .174, .174, .066, 12)
            rose.corona((0, 0, 0), .172, rays=9)
            for j in range(7):
                face.gem("gilt", (.184+.339*j, -.062, 1.741*flip), .112, .04, .047, 4)
            for j in range(4):
                face.gem("gilt", (2.541, -.062, (.179+.379*j)*flip), .036, .123, .049, 4)


def geometry():
    s = Atelier()
    for role, sign, y, z in PICTURES:
        canvas(s.local((13.8*sign, y, z), yaw=-90*sign), role)
    return s


def build(p):
    return geometry().finish("canvases")
