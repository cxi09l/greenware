"""A small depot whose level 1 leaves out a 30 cm awning, so it switches in far off, and whose level 2 leaves out a
latch. Keeping the awning alone would leave level 1 the same as level 0 and the latch's level never reached, so the
far-level note's step must also move the latch down a level. Made for that step."""
from greenware import Asset, box, drop


def build(p):
    a = Asset("depot")
    a.part(box(1.6, 1.2, 1.8, at=(0, 0, 0.9)), group="shed", material="wood")
    a.part(box(1.6, 0.5, 0.3, at=(0, -0.85, 1.9)), group="awning", material="wood")
    a.part(box(0.03, 0.02, 0.06, at=(0.5, -0.61, 1.0)), group="latch", material="metal")
    a.levels(count=3, awning=drop(1), latch=drop(2))
    return a
