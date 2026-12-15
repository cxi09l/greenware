"""Made things for M0-11: a box, cylinders and a loft, placed with on=, at= and turn=, in three materials.

A small rifle-like object: the muzzle points along -Y, the asset's front.
"""
from greenware import Asset, box, cylinder, loft

PARAMS = {"barrel": 0.51, "receiver": 0.30, "stock": 0.25}


def build(p):
    asset = Asset("made")
    receiver = asset.part(box(0.035, p.receiver, 0.07), group="receiver", material="metal", at=(0, 0, 0.10))
    asset.part(cylinder(radius=0.011, length=p.barrel, axis="-y"), group="barrel", material="metal",
               on=receiver, at=(0, -p.receiver / 2, 0.02))
    asset.part(loft([(0.04, 0.07), (0.04, 0.14)], length=p.stock, axis="+y"), group="stock",
               material="wood", on=receiver, at=(0, p.receiver / 2, 0))
    grip = asset.part(box(0.03, 0.04, 0.10), group="grip", material="wood", on=receiver,
                      at=(0, 0.06, -0.07), turn=(20, 0, 0))
    # a cylinder on a turned part, turned again: it lands in its parent's frame
    asset.part(cylinder(radius=0.008, length=0.05, axis="+x"), group="pin", material="roof", on=grip,
               at=(0.015, 0, -0.03), turn=(0, 0, 30))
    asset.part(loft([[(-0.01, -0.01), (0.01, -0.01), (0.01, 0.0), (0.0, 0.01), (-0.01, 0.0)]] * 2,
                    length=0.02, axis="+z"), group="sight", material="metal", on=receiver, at=(0, -0.10, 0.035))
    return asset
