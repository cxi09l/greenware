"""Fluted shafts with a second rank of water leaves beneath each volute."""
from math import pi

import numpy as np
from atelier import Atelier, TAU, Y, Z, unit


def shaft(s):
    # Entasis and twenty channels, held back from the astragal and the torus.
    m = 20
    a = np.linspace(0., TAU, 4*m+1)
    cut = .5 - .5*np.cos(a * m)
    z = np.array([2.035, 2.26, 4.42, 7.68, 7.91])
    r = np.array([.674, .672, .657, .578, .572])
    depth = np.array([0., .042, .042, .035, 0.])
    radial = np.column_stack((np.cos(a), np.sin(a), np.zeros_like(a)))
    tangent = np.column_stack((-np.sin(a), np.cos(a), np.zeros_like(a)))
    radii = r[:, None] - cut*depth[:, None]
    p = radial*radii[..., None] + z[:, None, None]*Z
    dr = np.gradient(radii, z, axis=0)
    dtheta = -.5*m*depth[:, None]*np.sin(a*m)/radii
    normals = unit(radial - tangent*dtheta[..., None] - dr[..., None]*Z)
    ambient = (1 - .175*cut) * np.array([.68, .91, 1, .86, .69])[:, None]
    s.grid("carrara", p, normals, tone=np.repeat(ambient[:, :, None], 3, axis=-1))


def leaves(s, count, z, height, basal, spread, phase=0):
    # In plan a pronounced central ridge rises and tips out over the lower row.
    # Each cut side narrows between lobes instead of approximating a smooth bell.
    width = basal*pi/count
    y = np.array([0., .12, .225, .315, .58, .815, 1.])
    top = np.array([.0, .24, .43, .54, .80, .94, .915])
    sizes = np.array([.43, .78, .97, .59, .8, .53, .27])
    ridge = np.array([.2, .74, 1., .95, .95, .82, .6])
    for i in range(count):
        leaf = s.local((0, 0, z), phase + i*360/count)
        f = np.array((-1., -.26, 0., .26, 1.))
        x = width*sizes[:, None]*f
        yp = -basal - spread*y[:, None] - width*ridge[:, None]*np.array(
            [.03, .23, .49, .23, .03])
        zp = top[:, None]*height + abs(f)*np.array([0, .03, .06, .04, .045, .035, .005])[:, None]
        p = np.stack((x, yp, zp), axis=-1)
        tone = np.empty_like(p)
        tone[:] = (.76, .62, .48)
        tone[:, 2] = (1., .96, .84)
        tone[:, (0, 4)] = (.95, .89, .8)
        leaf.grid("gilt", p[:-1], tone=tone[:-1])
        leaf.grid("gilt", p[-2:], tone=tone[-2:])


def geometry():
    s = Atelier()
    s.box("limestone", (0, 0, 1.53), (1.91, 1.91, .26), clip=.10, bevel=.037)
    s.lathe("carrara", [(.92, 1.66), (.91, 1.73), (.82, 1.78), (.76, 1.84),
                         (.74, 1.93), (.705, 2.035)], 32)
    s.lathe("gilt", [(.81, 1.78), (.838, 1.81), (.825, 1.855), (.765, 1.875)], 32)
    s.lathe("gilt", [(.706, 1.944), (.745, 1.967), (.745, 1.991), (.706, 2.001)], 32)
    shaft(s)
    s.lathe("gilt", [(.578, 7.905), (.626, 7.932), (.63, 7.98), (.62, 8.018),
                      (.596, 8.03), (.612, 8.11)], 32)
    s.lathe("bronze", [(.60, 8.11), (.607, 8.37), (.68, 8.63), (.75, 8.85),
                        (.864, 9.09), (.871, 9.22)], 24, tone=.74)
    leaves(s, 10, 8.098, .64, .593, .256)
    leaves(s, 8, 8.41, .80, .637, .355, 22.5)
    for i in range(4):
        cap = s.local(yaw=90*i)
        for orient in (-1, 1):
            scroll = cap.local(axes=((orient, 0, 0), Y, Z))
            a = np.linspace(-.5*pi, 1.45*pi, 16)
            r = np.linspace(.308, .047, len(a))
            arc = np.column_stack((.692+r*np.cos(a), -.762-.14*r, 9.055+r*np.sin(a)))
            root = [(.179, -.704, 8.72), (.39, -.77, 8.76)]
            scroll.pipe("gilt", np.vstack([root, arc]), np.linspace(.081, .043, len(arc)+2), 5, up=Y)
            scroll.gem("gilt", (.692, -.792, 9.048), .074, .074, .086)
        cap.corona((0, -.895, 9.156), .179, rays=9)
    s.box("gilt", (0, 0, 9.295), (1.926, 1.926, .15), clip=.29, bevel=.026)
    s.box("limestone", (0, 0, 9.45), (1.995, 1.995, .16), clip=.105, bevel=.026)
    s.contact(strength=.59)
    return s


def build(p):
    return geometry().finish("order", [("shaft", (0, 0, 5.465), (1.24, 1.24, 8.13)),
                                       ("foot", (0, 0, 1.65), (1.87, 1.87, .50))])
