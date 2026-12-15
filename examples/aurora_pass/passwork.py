"""A shared vocabulary of low-poly, vertex-painted parts for the alpine line."""
from math import cos, sin, pi
import numpy as np
from greenware import Asset, box, loft, cylinder, bevel, geom

INK = '#172A41'
OCEAN = '#17616E'
JADE = '#309590'
GOLD = '#ECB467'
CREAM = '#FFF1C7'
RED = '#B74436'


def rgb(c):
    return np.asarray(geom.srgb_hex(c)[:3] if isinstance(c, str) else c)


def color(c):
    v = rgb(c)
    return lambda xyz, normals: np.broadcast_to(v, xyz.shape)


class Shop:
    def __init__(self, name, *, metal=False, light=False):
        a = self.a = Asset(name)
        a.material("paint", base_color="#FFFFFF", roughness=.79)
        if metal:
            a.material("cast", base_color="#FFFFFF", roughness=.31, metallic=.42)
        if light:
            a.material("milkglass", base_color="#FFF2D0", roughness=.34, glow="#FFE4A8", glow_strength=.84)

    def put(self, group, c, shape, at=(0, 0, 0), mat="paint", **args):
        if c is not None:
            args["colors"] = c if callable(c) else color(c)
        return self.a.part(shape, group=group, material=mat, at=at, **args)

    def rect(self, group, c, size, at, mat="paint", b=0, **args):
        part = box(*size)
        if b:
            part = bevel(part, b, segments=1)
        return self.put(group, c, part, at, mat, **args)

    def rod(self, group, c, r, z0, z1, x=0, y=0, mat="cast", n=10, **args):
        return self.put(group, c, cylinder(r, z1-z0, sides=n), (x, y, z0), mat, **args)

    def face(self, group, c, outline, back, depth, mat="cast", x=0, z=0):
        path = np.asarray(outline)
        if np.sum(path[:,0]*np.roll(path[:,1],-1) - path[:,1]*np.roll(path[:,0],-1)) < 0:
            path = path[::-1]
        return self.put(group, c, loft([path,path], depth), (x,back,z), mat, turn=(90,0,0))
