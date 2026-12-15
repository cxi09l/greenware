"""The walking skeleton's asset: one box, 0.4 m wide, 0.3 m deep and 0.2 m high, resting on the ground."""
from greenware import Asset, box

PARAMS = {"width": 0.4, "depth": 0.3, "height": 0.2}


def build(p):
    asset = Asset("box")
    asset.part(box(p.width, p.depth, p.height), group="body", material="wood", at=(0, 0, p.height / 2))
    return asset
