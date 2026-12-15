"""M0-16's asset: a pot of reeds with far levels. The round pot is kept at every level, with fewer sides
further out; three bent stalks are kept and drawn coarser; their leaves are thinned, about half each level;
the pebbles on the soil are dropped from level 1. An attachment point sits on the pot's rim."""
from greenware import Asset, box, cylinder, drop, ribbon, stem

PARAMS = {"leaves": 8}


def build(p):
    asset = Asset("potted")
    pot = asset.part(cylinder(0.09, 0.16), group="pot", material="stone")
    for i in range(3):
        stalk = asset.part(stem(0.5, (0.006, 0.002), bend=25), group="stalk", material="bark", on=pot,
                           at=(0.03, 0, 0.16), turn=(12, 0, 120 * i))
        asset.parts(ribbon(0.09, 0.035, bend=15), group="leaf", material="leaf", on=stalk,
                    along=[0.2 + 0.75 * j / (p.leaves - 1) for j in range(p.leaves)],
                    turn=[(55.0, 0.0, 137.5 * j + 40 * i) for j in range(p.leaves)])
    for k, (x, y) in enumerate(((-0.04, 0.03), (0.05, -0.02), (-0.01, -0.05))):
        asset.part(box(0.025, 0.02, 0.012, at=(x, y, 0.166), turn=(0, 0, 35 * k)), group="pebble",
                   material="stone", on=pot)
    asset.attach("rim", on=pot, at=(0.09, 0, 0.16))
    asset.levels(leaf="thin", pebble=drop(from_level=1))
    return asset
