"""The gallery's masonry openings and radial bronze joinery."""
from math import cos, sin, pi
import numpy as np

from atelier import Y, Z, X, TAU, WHITE


def arch(s, role, half, y, depth, sill, spring, radius, top, n=24, tone=WHITE):
    """A full open arch through the wall, with side piers and continuous curved soffit."""
    if top <= spring + radius:
        raise ValueError("A masonry arch needs headroom")
    for side in (-1, 1):
        s.box(role, (side*(half+radius)/2, y, (spring+sill)/2),
              (half-radius, depth, spring-sill), tone)
    a = np.linspace(-pi/2, pi/2, n+1)
    x = np.r_[-half, radius*np.sin(a), half]
    bottom = np.r_[spring, spring+radius*np.cos(a), spring]
    skirt = np.column_stack((x, np.full_like(x, y-depth*.5), bottom))
    line = np.column_stack((x, np.full_like(x, y-depth*.5), np.full_like(x, top)))
    s.grid(role, [skirt, line], -Y, tone=tone)
    s.grid(role, [line + depth*Y, skirt + depth*Y], Y, tone=tone)
    s.grid(role, [line, line + depth*Y], Z, tone=tone)
    u = -np.column_stack((np.sin(a), 0*a, np.cos(a)))
    s.grid(role, [skirt[1:-1]+depth*Y, skirt[1:-1]], np.stack((u, u)), tone=tone)
    for i in (0, -1):
        left = [skirt[i], line[i], line[i] + depth*Y, skirt[i] + depth*Y]
        s.flat(role, left if not i else left[::-1], tone)


def order_arch(s, radius, spring, y, height, width, depth, role, n=24, tone=WHITE):
    """Trim an arch and run the same profile down both jambs."""
    s.band(role, (0, y, spring), radius, radius+width, depth, div=n, tone=tone)
    if height:
        for side in (-1, 1):
            s.box(role, (side*(radius+.5*width), y, spring-height*.5),
                  (width, depth, height), tone)


def fanlight(s, r, spring, sill, y, bars=5, n=16):
    """Sunburst muntins. Spaces between the bronze bars transmit direct light."""
    base = spring - sill
    s.box("bronze", (0, y, spring), (2*r, .21, .156))
    s.box("bronze", (0, y, sill+base*.36), (2*r, .158, .076))
    for i in range(1, bars+1):
        x = -r + i*2*r/(bars+1)
        w = .115 if i % 2 else .068
        s.box("bronze", (x, y, sill + base/2), (w, .165, base), tone=.82)
        s.box("gilt", (x, y, sill+.153), (w+.09, .26, .226))
    c = np.array([0., y, spring])
    for rad, size, role in ((.232, .095, "gilt"), (.788, .06, "bronze")):
        s.band(role, c, r*rad-size*.5, r*rad+size*.5, .15, div=n)
    for i in range(1, 12):
        a = i*pi/12
        axis = np.array([cos(a), 0, sin(a)])
        s.beam("bronze", c+axis*(.228*r), c+axis*r, .083 if i%2 == 0 else .048, .113)
    for side in (-1, 1):
        front = s.local(c, yaw=(0 if side == 1 else 180))
        front.gem("gilt", (0, -.08, 0), r*.21, r*.21, .107, 14)


def crest(s, center=(0, 0, 0), size=1.):
    """A royal-blue cartouche on the front of an architectural panel."""
    w = s.local(center)
    w.band("gilt", (0, 0, 0), .77*size, .873*size, .207*size, a0=0, a1=TAU, div=20)
    w.gem("lapis", (0, -.037*size, 0), .795*size, .795*size, .095*size, 20)
    w.corona((0, -.12*size, 0), .726*size, rays=12)


def ribs(s, base=0, width=7, front=0, z=1):
    """Continuous rails at the transition between the dado and picture plaster."""
    for role, rise, height, depth in (
        ("verde", .50, .52, .255), ("limestone", .12, .24, .37),
        ("gilt", .799, .078, .313), ("carrara", .909, .142, .325),
    ):
        s.box(role, (base, front-depth*.5, z + rise), (width, depth, height))
