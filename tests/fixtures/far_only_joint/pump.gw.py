"""A hand pump's lever: the real handle is a part that is there at full detail only; the far stand-in for it is a
single part shown from far level 2, and it is given its own hinge, so it exists at no level where it is at rest."""
from greenware import Asset, box, cylinder, drop, hinge, show_from


def build(p):
    a = Asset("pump")
    a.material("iron")
    base = a.part(box(0.5, 0.5, 0.2), group="base", material="iron", at=(0, 0, 0.1))
    rim = a.part(cylinder(0.2, 0.05), group="rim", material="iron", on=base, at=(0, 0, 0.1))
    a.part(box(0.04, 0.04, 0.3), group="detail", material="iron", on=rim, at=(0.1, 0, 0.15))
    a.part(box(0.6, 0.06, 0.06), group="standin", material="iron", on=rim, at=(0, 0, 0.2),
           moves=hinge("y", (-30, 30)), key="handle")
    a.levels(count=4, detail=drop(1), standin=show_from(2))
    return a
