"""A lopsided crate for collision and gameplay data (M0-19): a box body with three unequal sides, turned about
all three axes and off the origin; a slanted metal handle, fitted with a capsule; and a lid of two parts, one
turned, fitted with a convex hull. It names a surface for each group, its mass, and a studio's own data."""
from greenware import Asset, box, cylinder

PARAMS = {"mass_kg": 12.5}


def build(p):
    a = Asset("crate")
    body = a.part(box(0.6, 0.4, 0.35, at=(0, 0, 0.175)), group="body", material="wood", at=(0.3, -0.1, 0.0),
                  turn=(4, -3, 25))
    a.part(cylinder(0.015, 0.3, axis="+x"), group="handle", material="metal", on=body, at=(0, -0.23, 0.25),
           turn=(0, 12, 0))
    lid = a.part(box(0.62, 0.42, 0.03), group="lid", material="wood", on=body, at=(0, 0, 0.365))
    a.part(box(0.2, 0.15, 0.05), group="lid", material="wood", on=lid, at=(0.1, 0.05, 0.04), turn=(0, 0, 15))
    a.collision(groups=["body"], shape="box")
    a.collision(groups=["handle"], shape="capsule")
    a.collision(groups=["lid"], shape="hull")
    a.gameplay(surface={"body": "wood", "handle": "metal", "lid": "wood"}, mass_kg=p.mass_kg,
               project={"studio": {"loot_table": "crate_small", "breakable": True}})
    return a
