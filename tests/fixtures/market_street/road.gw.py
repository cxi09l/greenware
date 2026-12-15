"""The market street's road: one slab of stone, its top at z = 0."""
from greenware import Asset, box

PARAMS = {"width": 12.0, "length": 40.0}


def build(p):
    a = Asset("road")
    a.part(box(p.width, p.length, 0.2), group="road", material="stone", at=(0, 0, -0.1))
    return a
