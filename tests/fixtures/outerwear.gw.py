"""A small articulated display form with two coats for testing outfit revisions."""
from greenware import Asset, box, drop, ellipsoid, tube

PARAMS = {"levels": 2, "width": .155, "panels": 16, "omit": False, "chest": .14, "paint": False}


def build(p):
    a = Asset("outerwear")
    hip = a.bone("hip", length=.20, role="hips")
    torso = a.bone("torso", length=.34, on=hip, role="spine")
    neck = a.bone("neck", length=.12, on=torso, role="neck")
    a.part(tube(.2, radius=(.13, .11)), on=hip, group="base", material="canvas")
    a.part(tube(.34, radius=(.11, p.chest)), on=torso, group="body", material="canvas",
           colors=(lambda xyz, normals: .7 + .1 * normals) if p.paint else None)
    a.part(ellipsoid(.09, .09, .12, at=(0, 0, .116)), on=neck, group="head", material="wood")
    a.part(ellipsoid(p.width, .15, .225, segments=p.panels, rings=8, at=(0, 0, .142)),
           on=torso, group="jacket", material="cloth")
    a.slot("short_coat", groups=["jacket"])
    a.part(box(.347, .316, .441, at=(0, 0, .075)), on=torso, group="overcoat", material="cloth")
    a.slot("long_coat", groups=["overcoat"])
    a.part(box(.02, .015, .03, at=(0, -.14, .22)), on=torso, group="pin", material="metal")
    a.part(box(.064, .03, .04, at=(0, 0, .11)), on=neck, group="label", material="cloth")
    rules = {"pin": drop(1)}
    if p.omit:
        rules.update(jacket=drop(1), overcoat=drop(1))
    if p.levels == 3:
        rules["label"] = drop(2)
    a.levels(p.levels, **rules)
    return a
