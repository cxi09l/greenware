"""A roadside fir with drooping branches, a woody stem and a pair of crossed cards in the distance."""
from math import cos, radians, sin

from greenware import Asset, card, drop, ellipsoid, tube

PARAMS = {"size": 256, "cover": .30, "height": 3.20}


def build(p):
    tree = Asset("ridge_fir")
    tree.material("bark", base_color="#714634")
    tree.material("shade", base_color="#275043")
    tree.material("fir", base_color="#317054")
    tree.material("tip", base_color="#548356")
    tree.material("cone", base_color="#AD6941")
    h = p.height / 3.2
    tree.part(tube(2.95 * h, (.095, .026)), group="trunk", material="bark")
    for tier, (r, z) in enumerate(((.84, .56), (.72, 1.03), (.59, 1.46), (.46, 1.86), (.32, 2.27))):
        tree.part(tube(.86 * h, (r * .80, .016), at=(0, 0, z * h)), group="crown",
                  material=("shade", "fir", "fir", "fir", "tip")[tier])
        for i in range(9):
            angle = i * 40 + 19 * tier
            dx, dy = cos(radians(angle)), sin(radians(angle))
            tree.part(ellipsoid(.50 * r, .23 * r, .18 * r, segments=10, rings=6,
                                at=(dx * r * .53, dy * r * .53, (z + .098) * h),
                                turn=(0, 17, angle)), group="bough", material="shade" if i % 3 == 1 else "fir")
            if i % 3 == 1 and tier == 1:
                tree.part(ellipsoid(.027, .027, .058, segments=8, rings=4,
                                    at=(dx * r * .91, dy * r * .91, (z - .104) * h)), group="cones", material="cone")
    tree.levels(3, cones=drop(1), last=card(pixels=p.size))
    tree.targets(cover_by_band={1: .1, 2: p.cover}, triangles={2: 4})
    return tree
