"""Asymmetric signal strips. Follow the edges through the switch and watch the root stay put."""
from greenware import Asset, box, ribbon

PARAMS = {"extra": False, "slide": True, "ramp": False}


def build(p):
    a = Asset("signal")
    a.material("sail", base_color="#ed7935", roughness=0.8)
    a.material("base", base_color="#1b5160")
    a.part(box(2.5, .32, .12, at=(0, 0, .06)), group="foot", material="base")
    for i in range(3):
        values = {"tint": .15 + .3 * i, "wet": .82 - .25 * i}
        if p.extra:
            values["frost"] = .5
        a.part(ribbon(1.6 - .24*i, .38, profile=(.6, 1., .5)), group="flags", material="sail",
               at=(.8 * i - .8, .04 * (i-1), .12), turn=(0, -14 + i*9, 21), values=values)
    a.levels(count=2, flags="thin")
    a.behaviour("wind", reference_height=1.9)
    if p.slide:
        a.behaviour("level_slide")
    if p.ramp:
        a.behaviour("colour_ramp", root=(.04, .2, .9), tip=(1., .78, .075), root_height=.12, reference_height=1.45)
    return a
