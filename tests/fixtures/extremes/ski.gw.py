"""A ski of 10 cm planks along Y, lying on Z = 0, with an optional raised tip at its front."""
from greenware import Asset, box, declare

PARAMS = {
    "length": declare.number(1.6, 1.2, 2.0, step=0.05, unit="m", describe="ski length"),
    "tip": declare.toggle(True, describe="a raised tip at the front"),
}


def build(p):
    a = Asset("ski")
    planks = round(p.length * 10)
    for i in range(planks):
        a.part(box(0.1, 0.1, 0.02), group="ski", material="wood", at=(0, (i + 0.5) * 0.1 - p.length / 2, 0.01))
    if p.tip:
        a.part(box(0.1, 0.12, 0.02, turn=(-30, 0, 0)), group="ski", material="wood",
               at=(0, -p.length / 2 - 0.05, 0.04))
    return a
