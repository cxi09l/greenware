"""The continuous vaulted ceiling and its enclosing copper vault."""
from math import pi
import numpy as np

from atelier import Atelier, Y, Z
from tides import SPRING, VAULT_RADIUS


def geometry():
    s = Atelier()
    center = np.array((0, 0, SPRING))
    a = np.linspace(-pi/2, pi/2, 81)
    radial = np.column_stack((np.sin(a), 0*a, np.cos(a)))
    inside = center + radial*VAULT_RADIUS
    uv = np.stack(np.meshgrid([0., 1.], np.linspace(0, 1, len(a))), axis=-1)
    surf = inside[:, None, :] + np.array([-21.*Y, 21.*Y])
    s.grid("fresco", surf, -np.repeat(radial[:, None, :], 2, axis=1), uv=uv)
    a = np.linspace(-pi/2, pi/2, 97)
    radial = np.column_stack((np.sin(a), 0*a, np.cos(a)))
    outside = center + 9.492*radial
    surf = outside[:, None, :] + np.array([-21.087*Y, 21.087*Y])
    m = np.linspace(-1, 1, len(a))
    panel = np.column_stack((.82+.13*np.cos(m*121), .91+.068*np.cos(m*121), .93+.062*np.cos(m*121)))
    s.grid("patina", surf, -np.repeat(radial[:, None, :], 2, axis=1), reverse=True,
           tone=np.repeat(panel[:, None, :], 2, axis=1))
    # Real standing seams and a heavy ridge beam. The wide horizontal eaves
    # close the upper edge of the passage roof, which drains to the outside.
    for r in radial[2:-1:3]:
        outer = center + r*9.524
        s.beam("patina", outer-21.03*Y, outer+21.03*Y, .086, .11, along=r)
    for sign in (-1, 1):
        s.box("limestone", (sign*9.245, 0, 14.068), (1.095, 42., .17))
        s.box("patina", (sign*9.578, 0, 14.154), (.68, 42., .112))
        s.box("gilt", (sign*8.827, 0, 14.092), (.328, 42., .181))
        for a0 in (.293, .681, 1.186):
            angle = sign*a0
            direction = np.array([np.sin(angle), 0, np.cos(angle)])
            centerline = center + direction*(VAULT_RADIUS-.064)
            s.beam("gilt", centerline-21*Y, centerline+21*Y, .133, .143, along=direction)
    s.box("bronze", (0, 0, 23.566), (.59, 42., .28), bevel=.093)
    s.box("gilt", (0, 0, 23.741), (.167, 42., .143), bevel=.04)
    s.join_plane(1, -21., 21.)  # the two thick end walls share this section
    return s


def build(p):
    return geometry().finish("vault")
