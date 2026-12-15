from greenware import Asset, box

PARAMS = {}


def build(p):
    asset = Asset("panels")
    root = asset.bone("root")
    for name, x in (("left", -0.10), ("right", 0.10)):
        joint = asset.bone(name, on=root, at=(x, 0, 0), length=0.5)
        asset.part(box(0.20, 0.04, 0.5, at=(0, 0, 0.25)), on=joint, group=name, material="cloth")
    return asset
