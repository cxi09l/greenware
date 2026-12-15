"""A market stand whose level 1 brings in a stand-in awning 30 cm thick: a stand-in that wide can show only where
it draws 1.5 pixels, so level 1 switches in where the stand is a few pixels across. Made for the far-level note's
step when level 1 itself hardly shows and no group's rule can be kept instead."""
from greenware import Asset, box, drop, show_from


def build(p):
    a = Asset("stand")
    a.part(box(1.2, 0.6, 0.04, at=(0, 0, 0.9)), group="counter", material="wood")
    for x in (-0.55, 0.55):
        a.part(box(0.05, 0.05, 1.6, at=(x, 0.25, 0.8)), group="posts", material="wood")
    a.part(box(0.02, 0.02, 0.02, at=(0, 0, 0.93)), group="coin", material="metal")
    a.part(box(1.2, 0.6, 0.3, at=(0, 0, 1.75)), group="awning", material="wood")
    a.levels(count=2, coin=drop(1), awning=show_from(1))
    return a
