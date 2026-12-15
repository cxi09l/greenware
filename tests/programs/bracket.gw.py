"""A wall bracket with attachment points: one on its turned plate, one on its swinging arm, one on the lamp
holder that rides on the arm, and one with the longest name allowed. With swing=0 the arm is fixed, so the
asset has attachment points and no moving parts. M0-18's test program."""
from greenware import Asset, box, cylinder, hinge

PARAMS = {"swing": 1}

LONGEST = "s" + "0123456789" * 5 + "abcdef"  # 57 characters: its node, socket_<name>, is 64


def build(p):
    asset = Asset("bracket")
    plate = asset.part(box(0.3, 0.02, 0.4, at=(0, 0, 0.2)), group="plate", material="metal", turn=(0, 0, 30))
    arm = asset.part(box(0.25, 0.03, 0.03, at=(0.125, 0, 0)), group="arm", material="metal", on=plate,
                     at=(0.05, -0.02, 0.3), turn=(0, 0, -20),
                     moves=hinge("z", (-80, 80)) if p.swing else None)
    holder = asset.part(cylinder(0.02, 0.05, axis="-z"), group="holder", material="wood", on=arm,
                        at=(0.24, 0, -0.015), turn=(15, 0, 0))
    asset.attach("wall", on=plate, at=(0, 0.01, 0.2))
    asset.attach("tip", on=arm, at=(0.25, 0.004, 0.006))
    asset.attach("lamp", on=holder, at=(0.012, -0.007, -0.031))
    asset.attach(LONGEST, on=plate, at=(-0.1, -0.01, 0.35))
    return asset
