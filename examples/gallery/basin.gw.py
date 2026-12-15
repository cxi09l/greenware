"""Maritime plinth. A broad lower quay gives an uninterrupted circuit at the water."""
from atelier import Atelier, X, Y, Z, outline
from tides import RAISED
import numpy as np


def pad(s, role, x, y, lower, high, chamfer, prior=None, tone=1):
    p = outline(2*x, 2*y, chamfer)
    p = np.column_stack((p, np.zeros(len(p))))
    if prior is not None:
        s.strip(role, prior, p+lower*Z, tone)
    s.strip(role, p+lower*Z, p+high*Z, tone)
    return p+high*Z


def stair(s, width, count, run, rise, cheek):
    """The local stair starts at the foot and climbs towards +Y."""
    half = width/2
    slope = rise/run
    for i in range(count):
        y = (i+.5)*run
        z = (i+1)*rise
        s.box("limestone", (0, y, (z-.161)/2), (width-.024, run, z+.023))
        s.box("carrara", (0, y-.015, z-.042), (width, run+.032, .084), bevel=.014)
    for sign in (-1, 1):
        wall = s.local((sign*(half+cheek/2), 0, 0))
        for i in range(count):
            h = (i+1)*rise+.438
            wall.box("limestone", (0, run*(.5+i), h*.5), (cheek, run, h))
        for role, thick, w, lift in (("verde", .148, .117, .435),
                                      ("limestone", .146, .153, .583),
                                      ("gilt", .044, .082, .671)):
            wall.beam(role, (0, -.08, lift-slope*.08),
                      (0, count*run+.08, lift+count*rise+slope*.08), thick, cheek+w, along=X)
        for k in (0, count):
            pier = wall.local((0, k*run, k*rise))
            pier.box("limestone", (0, 0, .376), (cheek+.28, cheek+.28, 1.212), clip=.055, bevel=.056)
            pier.box("verde", (0, 0, 1.025), (cheek+.393, cheek+.393, .111), bevel=.029)
            pier.lathe("gilt", [(.26, 1.08), (.29, 1.142), (.238, 1.269), (.082, 1.412)], 12)


def geometry():
    s = Atelier()
    # The water plane lies at -3.5 m. Visible courses and wave breaks continue under it.
    high_edge = None
    upper = None
    for low, high, dx, role in ((-5.83, -3.26, 0., "basalt"), (-3.26, -3.134, .104, "verde"),
                                (-3.134, -2.642, .034, "limestone"), (-2.642, -2.4, .19, "carrara")):
        high_edge = pad(s, role, 24.31+dx, 42.81+dx, low, high, 5.5, high_edge)
    s.flat("flags", high_edge, tile=4.)
    s.flat("basalt", (high_edge-3.43*Z)[::-1])
    for low, high, dx, role in ((-2.4, -1.974, .183, "limestone"),
                                (-1.974, -1.849, .074, "verde"), (-1.849, -.51, 0., "limestone"),
                                (-.51, -.341, .132, "verde"), (-.341, 0, .247, "carrara")):
        upper = pad(s, role, 19.253+dx, 29.003+dx, low, high, 1.75, upper)
    # The central hall has its own laid pavement. These four trapezoids stop at the
    # inside perimeter, including the returns behind the big stair at the north door.
    lo, hi = -21.11, 21.11
    for sign in (-1, 1):
        end = s.local(yaw=0 if sign<0 else 180)
        end.flat("flags", [(-17.75, -29.25, 0), (17.75, -29.25, 0),
                           (19.5, -27.5, 0), (19.5, lo, 0),
                           (-19.5, lo, 0), (-19.5, -27.5, 0)], tile=4.)
        end.flat("flags", [(14, lo, 0), (19.5, lo, 0), (19.5, hi, 0), (14, hi, 0)], tile=4.)
        stair(end.local((0, -36.45, -2.4)), 15.04, 15, .48, .16, .694)
        for x in (-8.918, 8.918):
            end.box("limestone", (x, -24.89, .352), (1.558, 1.558, .704), clip=.1, bevel=.053)
            urn = end.local((x, -24.89, 0))
            urn.lathe("verde", [(.822, .704), (.731, .876), (.701, .945)], 16)
            urn.lathe("bronze", [(.622, .945), (.43, 1.255), (.641, 1.452), (.75, 1.83)], 18)
            urn.lathe("gilt", [(.75, 1.83), (.76, 1.963), (.69, 2.)], 18)
        # Projecting wave breaks give the podium a real foundation at every axis.
        for i in range(-5, 6):
            y = 6.79*i
            end.box("basalt", (24.305, y, -3.624), (.872, 1.61, 2.15), bevel=.104)
            end.box("carrara", (24.34, y, -2.532), (.995, 1.744, .267), bevel=.047)
        stair(s.local((sign*22.57, 0, -2.4), yaw=90*sign), 5.72, 13, 3.07/13, 2.4/13, .48)
    stair(s.local((0, 26.05, 0), yaw=180), 10.35, 8, .436, .175, .561)
    s.box("limestone", (0, 21.82, .635), (11.45, 1.484, 1.527), bevel=.022)
    return s


def build(p):
    colliders = [("quay", (0, 0, -2.684), (48.72, 85.66, .568))]
    for i, sign in enumerate((-1, 1)):
        colliders.append((f"apron_{i}", (0, sign*25.18, -.155), (38.977, 8.14, .31)))
        colliders.append((f"aisle_{i}", (sign*16.75, 0, -.155), (5.5, 42.22, .31)))
        for step in range(15):
            z = .16*(step+1)
            colliders.append((f"stair_{i}_{step}", (0, sign*(36.21-.48*step), -2.4+.5*z),
                              (15.04, .48, z)))
        for step in range(13):
            z = 2.4*(step+1)/13
            colliders.append((f"side_{i}_{step}", (sign*(22.57-(step+.5)*3.07/13), 0, -2.4+.5*z),
                              (3.07/13, 5.72, z)))
    for i in range(8):
        z = (i+1)*.175
        colliders.append((f"lookout_{i}", (0, 25.832-i*.436, z*.5), (10.35, .436, z)))
    colliders.append(("lookout", (0, 21.82, RAISED/2), (11.45, 1.484, RAISED)))
    return geometry().finish("basin", colliders)
