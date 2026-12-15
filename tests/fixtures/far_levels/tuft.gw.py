"""A tuft of grass whose leaves are thinned at every far level, each level's survivors wider than the last, so its
last level switches in where the tuft is under 13 pixels across though no one group sets that distance. Its seed drops at level 4,
so asking for fewer levels must also take that rule out. Made for the far-level note's step of fewer levels."""
from greenware import Asset, box, cylinder, drop, ribbon, stem


def build(p):
    a = Asset("tuft")
    base = a.part(cylinder(0.05, 0.03), group="clump", material="stone")
    for i in range(4):
        blade = a.part(stem(0.3, (0.004, 0.0015), bend=20), group="blade", material="bark", on=base,
                       at=(0.02, 0, 0.03), turn=(10, 0, 90 * i))
        a.parts(ribbon(0.06, 0.02, bend=10), group="leaf", material="leaf", on=blade,
                along=[0.3 + 0.1 * j for j in range(6)], turn=[(50.0, 0.0, 137.5 * j + 30 * i) for j in range(6)])
    for x in (-0.03, 0.03):
        a.part(box(0.01, 0.01, 0.006, at=(x, 0.03, 0.033)), group="pebble", material="stone", on=base)
    a.part(box(0.004, 0.004, 0.004, at=(0, -0.03, 0.032)), group="seed", material="leaf", on=base)
    a.levels(count=5, leaf="thin", pebble=drop(1), seed=drop(4))
    return a
