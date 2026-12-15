"""A walking field surveyor. All shape tables are in design millimetres, +Z up."""
import numpy as np
from greenware import Asset, declare

from balance import HEIGHT, SIDES, clips, register
from cut import Pattern
from expression import features, hat
from fieldwear import SKIN, arm, boot, pants, shirt

PARAMS = {
    "height": declare.number(HEIGHT, 1.54, 1.98, unit="m"),
    "breadth": declare.number(1., .86, 1.18),
    "stride": declare.number(1.04, .82, 1.18, unit="m"),
    "vest": declare.toggle(True),
}


def build(p):
    a = Asset("surveyor")
    for name, roughness, metal in [("skin", .52, 0), ("twill", .87, 0), ("canvas", .74, 0),
                                   ("hide", .54, 0), ("fittings", .31, .84), ("glass", .19, 0)]:
        a.material(name, base_color="#ffffff", roughness=roughness, metallic=metal)
    scale = p.height/HEIGHT * .001 * np.array([p.breadth, np.sqrt(p.breadth), 1.])
    root, rig, joints = register(a, scale)
    s = Pattern(a, root, scale)
    features(s, SKIN)
    hat(s)
    shirt(s, p.vest)
    pants(s)
    for side, sign in SIDES.items():
        arm(s, side, sign)
        boot(s, side, sign)
    clips(a, rig, joints, scale, p.stride)
    return a
