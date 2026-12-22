"""A square terracotta planter for a roof or terrace."""
import palette as P
from greenware import declare
from kit import Build

PARAMS = {"side": declare.number(.56, .3, 1.2, unit="m"), "height": declare.number(.36, .2, .8, unit="m")}


def build(p):
    b = Build("planter_box")
    s, h = p.side, p.height
    b.box(P.TERRACOTTA_LIGHT, (0, 0, h/2), (s, s, h), "stone")
    for y in (-s/2, s/2):
        b.box("#C98D69", (0, y, h-.02), (s+.035, .035, .05), "stone")
        b.box("#C98D69", (y, 0, h-.02), (.035, s-.04, .05), "stone")
        b.box(P.TERRACOTTA, (0, y*1.005, h*.3), (s*.7, .012, .03), "stone")
    b.box(P.SOIL, (0, 0, h), (s-.08, s-.08, .028), "bark")
    return b.asset()
