"""Wheels, lamps and lofted bodywork shared by the vehicles."""
import numpy as np

from kit import lin

TYRE, STEEL, DARK = "#27232F", "#9A9BA3", "#4A4552"


def wheel(b, x, y, radius=.31, width=.2, side=1):
    """A road wheel on an axle along X. `side` is the outward direction."""
    b.rod(TYRE, (x-width/2, y, radius), (x+width/2, y, radius), radius, "matte", 14)
    b.hoop("#1C1922", (x+side*width/2, y, radius), radius*.8, radius*.085, (1, 0, 0), "matte", 14, 4)
    out = x+side*(width/2+.008)
    b.rod(STEEL, (out-side*.02, y, radius), (out+side*.004, y, radius), radius*.6, "iron", 12)
    b.hoop("#C9C6C2", (out+side*.006, y, radius), radius*.55, .012, (1, 0, 0), "brass", 12, 3)
    for i in range(5):
        a = i*1.2566
        dy, dz = np.cos(a), np.sin(a)
        b.rod(DARK, (out+side*.006, y+dy*radius*.14, radius+dz*radius*.14),
              (out+side*.006, y+dy*radius*.48, radius+dz*radius*.48), .026, "iron", 4, end=.018, caps=False)
    b.rod("#CBB093", (out, y, radius), (out+side*.035, y, radius), radius*.17, "brass", 6)


def body(b, colour, sections, mat="gloss", sides=20):
    """Loft a rounded body through (y, half width, bottom, top, squareness) sections, front to back."""
    t = np.arange(sides)*2*np.pi/sides
    rings = []
    for y, half, low, high, power in sections:
        c, s = np.cos(t), np.sin(t)
        x = half*np.sign(c)*np.abs(c)**(2/power)
        z = (low+high)/2+(high-low)/2*np.sign(s)*np.abs(s)**(2/power)
        rings.append(np.stack([x, np.full(sides, y), z], axis=-1))
    lattice = np.stack(rings)
    # Rows run toward +Y and the ring runs from +X over the top, so the skin faces out.
    b.grid(lin(colour), lattice, mat, cyclic=True)
    b.polys(colour, [lattice[0][:]], mat)
    b.polys(colour, [lattice[-1][::-1]], mat)
