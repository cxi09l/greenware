"""A skier's figure, as plain boxes, standing on Z = 0: its height comes from the skier family."""
from greenware import Asset, box
from skier import SKIER

PARAMS = {**SKIER}


def build(p):
    a = Asset("figure")
    a.material("coat", base_color=p.coat)
    h = p.height
    a.part(box(0.34, 0.22, 0.47 * h), group="legs", material="cloth", at=(0, 0, 0.235 * h))
    a.part(box(0.42, 0.26, 0.38 * h), group="body", material="coat", at=(0, 0, 0.66 * h))
    a.part(box(0.2, 0.22, 0.14 * h), group="head", material="skin", at=(0, 0, 0.92 * h))
    return a
