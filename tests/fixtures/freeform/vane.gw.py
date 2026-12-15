"""A desk indicator. Two faces meet along a seam with separate UVs, paint and wear."""
import numpy as np

from greenware import Asset, box, hinge, mesh

PARAMS = {"mode": "fixed", "alpha": 0.50}


def build(p):
    asset = Asset("vane")
    root = bone = None
    if p.mode == "skin":
        root = asset.bone("base", at=(0, 0, 0))
        bone = asset.bone("pointer", on=root, length=0.5)
    base = asset.part(box(.44, .20, .09), group="base", material="wood", on=root)
    p0, p1, p2, p3 = (0, 0, .07), (.37, 0, .12), (.30, 0, .39), (-.05, 0, .52)
    points = np.array([p0, p1, p2, p0, p2, p3])
    indices = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.uint32)
    t = np.arange(6, dtype=np.float32) / 8
    shape = mesh(points, indices, normals=np.tile([0., -1., 0.], (6, 1)),
                 uv0=[[.125, .25], [.75, .25], [.75, .875], [.25, .375], [.625, .75], [.125, .875]],
                 colors=[[1, .25, 0, 1], [.25, .75, .5, 1], [0, .5, 1, .75],
                         [1, .5, .25, p.alpha], [.25, 1, .5, .25], [.5, .25, 1, 1]],
                 values={"wear": t, "ink": t[::-1], "edge": np.array([1, 0, 1, 0, 1, 0])})
    if p.mode == "moving":
        asset.part(shape, group="pointer", material="metal", on=base, moves=hinge("z", angle=(-37, 23)))
    elif p.mode == "skin":
        asset.part(shape, group="pointer", material="metal", on=bone)
    else:
        asset.part(shape, group="pointer", material="metal", on=base)
    return asset
