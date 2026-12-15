"""One deep side aisle. Local front is the view from the nave."""
import numpy as np

from atelier import Atelier, Y, Z, X
from bays import arch, order_arch, fanlight, crest, ribs


def inner(s):
    arch(s, "limestone", 3.5, 0, 1.24, 9.53, 9.68, 2.684, 13.84)
    for side in (-1, 1):
        c = s.local(yaw=180 if side == 1 else 0)
        c.band("carrara", (0, -.681, 9.68), 2.678, 3.12, .153, div=24)
        c.band("gilt", (0, -.785, 9.68), 2.69, 2.795, .096, div=24)
        c.band("gilt", (0, -.737, 9.68), 3.081, 3.178, .115, div=24)
        # Chamfered keystone with the same shell as the lower mooring blocks.
        c.box("carrara", (0, -.756, 12.615), (.67, .26, .76), clip=.04, bevel=.034)
        c.fan((0, -.889, 12.37), .62, .52, n=7)
        for hand in (-1, 1):
            crest(c, (2.51*hand, -.634, 12.056), .572)
    for j, role in enumerate(("gilt", "verde", "carrara", "gilt", "limestone")):
        lo, hi, d = [(12.986, 13.06, 1.59), (13.06, 13.43, 1.57),
                     (13.43, 13.69, 1.86), (13.69, 13.786, 1.95),
                     (13.786, 14.0, 2.05)][j]
        s.box(role, (0, 0, (lo+hi)/2), (7., d, hi-lo))
    s.box("bronze", (0, -.804, 13.304), (7, .094, .236))
    for i in range(14):
        s.box("gilt", (-3.25+.5*i, -.848, 13.336), (.297, .158, .206))


def lateral(s):
    # Inside the aisle the paint plane stands 20 cm clear of the load-bearing wall.
    # A broad limestone dado and head course wrap through all six adjacent bays.
    sill, spring, radius = 7.24, 9.56, 2.18
    s.box("limestone", (0, 5.44, sill*.5), (7, .88, sill))
    arch(s, "limestone", 3.5, 5.44, .88, sill, spring, radius, 12.62)
    fanlight(s, radius, spring, sill, 5.343)
    s.box("verde", (0, 4.96, 6.723), (7, .16, .276))
    s.box("carrara", (0, 4.943, 6.996), (7, .267, .27))
    s.box("gilt", (0, 4.894, 7.152), (7, .206, .06))
    ribs(s, front=5., z=1.398)
    s.box("verde", (0, 4.946, .856), (7, .147, 1.084))
    s.box("limestone", (0, 4.843, .157), (7, .278, .314))
    for side in (-1, 1):
        inner = s.local((0, 5 if side<0 else 5.88, 0), yaw=0 if side<0 else 180)
        inner.box("carrara", (0, -.08, 7.273), (5.35, .32, .15))
        order_arch(inner, radius-.014, spring, -.075, 2.21, .274, .15, "carrara")
        order_arch(inner, radius+.206, spring, -.164, 2.23, .094, .104, "gilt" if side<0 else "bronze")
        for sign in (-1, 1):
            inner.box("carrara", (sign*2.32, -.157, spring), (.53, .239, .224))
        inner.box("limestone", (0, -.151, 11.947), (.568, .23, .619), bevel=.034)
    # Ground-storey exterior is articulated with splayed courses and a shell tympanum.
    face = s.local((0, 5.883, 0), yaw=180)
    for row in range(6):
        z = 1.355 + .824*row
        face.box("limestone", (0, -.042, z), (6.996, .134, .812), tone=.91+.024*(row%3), bevel=.014)
    for z, h, d, role in ((.28, .56, .49, "limestone"), (.688, .256, .42, "verde"),
                          (.872, .112, .346, "carrara"), (6.115, .41, .326, "limestone"),
                          (6.38, .12, .48, "carrara"), (6.697, .508, .29, "verde"),
                          (7.079, .25, .519, "carrara")):
        face.box(role, (0, -.5*d+.02, z), (7, d, h))
    face.box("verde", (0, -.155, 3.502), (4.71, .12, 3.814))
    face.box("limestone", (0, -.239, 3.502), (4.41, .10, 3.527), bevel=.047)
    face.fan((0, -.292, 2.532), 3.38, 2.09)
    for sign in (-1, 1):
        face.box("limestone", (sign*2.426, -.201, 3.502), (.22, .258, 4.036))
    for z in (1.412, 5.592):
        face.box("carrara", (0, -.221, z), (5.335, .405, .337))


def lean_to(s):
    # The ceiling floats under the fall of a real lead roof, from eaves to clerestory.
    s.box("carrara", (0, 2.791, 12.80), (7, 4.444, .36))
    s.box("verde", (0, 5.536, 12.742), (7, 1.112, .248))
    s.box("limestone", (0, 5.578, 12.987), (7, 1.374, .24))
    p = np.array([(-3.5, .593, 14.113), (3.5, .593, 14.113), (3.5, 6.352, 13.132),
                  (-3.5, 6.352, 13.132)])
    s.flat("patina", p)
    s.strip("patina", p-.134*Z, p)
    s.box("limestone", (0, 5.426, 12.413), (7, .996, .35))
    for i in range(7):
        x = i-3.
        s.beam("patina", (x, .62, 14.119), (x, 6.334, 13.146), .038, .052, along=X)
        s.box("limestone", (x, 5.873, 12.506), (.304, .45, .345))
    for y in (1.032, 4.573):
        s.box("gilt", (0, y, 12.57), (7, .114, .123))
    # The shell of the boss is let into the ceiling, with a rolled rim.
    s.lathe("lapis", [(1.287, 12.548), (1.410, 12.659)], 28, at=(0, 2.796, 0))
    s.lathe("gilt", [(1.222, 12.551), (1.261, 12.506), (1.359, 12.512),
                     (1.446, 12.624)], 28, at=(0, 2.796, 0), caps=False)
    light = s.local((0, 2.796, 12.547), axes=(X, Z, -Y))
    light.corona((0, 0, 0), 1.18, rays=14)


def geometry():
    s = Atelier()
    inner(s)
    lateral(s)
    lean_to(s)
    # Adjacent bays meet on identical full sections.
    s.join_plane(0, -3.5, 3.5)
    s.join_plane(2, 9.68, 9.56)
    s.join_plane(2, 0., direction=-1)
    s.contact(strength=.42)
    return s


def build(p):
    return geometry().finish("arcade", [("wall", (0, 5.323, 3.6), (7., 1.12, 7.2))])
