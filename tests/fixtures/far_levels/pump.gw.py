"""A hand-cranked well pump whose far levels switch in so far off that they hardly show: level 1 leaves out the kerb
stones, 17.32 cm high, so it can switch in only where they draw 1.5 pixels, 108 m away; levels 2 and 3 follow at
110 and 112 m, each a little further than the one before. Made for the far-level note, from the description in the
first dogfood check, not from its program."""
from greenware import Asset, box, cylinder, drop


def build(p):
    a = Asset("pump")
    a.part(box(0.5, 0.5, 0.3, at=(0, 0, 0.15)), group="plinth", material="stone")
    a.part(cylinder(0.09, 0.9, at=(0, 0, 0.3)), group="barrel", material="metal")
    a.part(cylinder(0.03, 0.3, axis="-y", at=(0, -0.09, 1.0)), group="spout", material="metal")
    a.part(box(0.04, 0.5, 0.04, at=(0, 0.25, 1.22)), group="handle", material="metal")
    a.part(cylinder(0.015, 0.12, at=(0, 0.48, 1.24)), group="grip", material="wood")
    for x, y, w, d in ((0, -0.34, 0.86, 0.18), (0, 0.34, 0.86, 0.18), (-0.34, 0, 0.18, 0.5), (0.34, 0, 0.18, 0.5)):
        a.part(box(w, d, 0.1732, at=(x, y, 0.0866)), group="kerb", material="stone")
    for x in (-0.07, 0.07):
        a.part(cylinder(0.012, 0.03, at=(x, -0.1, 0.3)), group="bolts", material="metal")
    for z in (0.5, 0.7, 0.9):
        a.part(box(0.01, 0.01, 0.01, at=(0, -0.095, z)), group="rivets", material="metal")
    a.levels(count=4, kerb=drop(1), bolts=drop(1), rivets=drop(2), grip=drop(3))
    return a
