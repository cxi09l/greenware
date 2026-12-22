"""A swan-necked street lamp with a domed hood over an opal globe.

The arm reaches toward +X. `ornate` adds the fluted column and brass collars.
"""
import numpy as np

import palette as P
from greenware import declare
from kit import Build, bezier

PARAMS = {"height": declare.number(4.3, 2., 6., unit="m"), "reach": declare.number(.72, .25, 1.4, unit="m"),
          "ornate": declare.toggle(True)}


def build(p):
    b = Build("lamp")
    h, reach = p.height, p.reach
    s = h/4.3
    b.can("#A79D94", (0, 0, 0), .215*s, .12*s, "stone", 10)
    b.can(P.NAVY, (0, 0, .11*s), .165*s, .08*s, "gloss", 10, top=.128*s)
    if p.ornate:
        base, tall = .17*s, h*.23
        b.can(P.NAVY, (0, 0, base), .132*s, tall, "satin", 12)
        for j in range(10):
            a = j*np.pi/5
            b.can(P.NAVY_GLINT if j % 2 else P.NAVY_DEEP, (.136*s*np.sin(a), .136*s*np.cos(a), base+.03),
                  .014*s, tall-.06, "iron", 4)
        for z, r in ((base, .162), (base+tall-.02, .17), (base+tall+.055, .16), (h*.845, .102), (h*.94, .086)):
            b.can(P.BRASS, (0, 0, z), r*s, .036*s, "brass", 10)
        b.can(P.NAVY, (0, 0, base+tall+.07), .098*s, .1*s, "satin", 8, top=.064*s)
    else:
        b.can(P.NAVY, (0, 0, .17*s), .098*s, 1.05*s, "satin", 10, top=.066*s)
    b.can(P.NAVY, (0, 0, h*.27), .064*s, h*.71, "gloss", 8, top=.047*s)
    b.orb(P.NAVY, (0, 0, h), (.062*s, .062*s, .085*s), "satin", 8, 5)
    # The neck leaves the post and curls over to carry the hood.
    hood = h*.875
    path = bezier([(0, 0, h*.86), (reach*.16, 0, h*.968), (reach*.55, 0, h*.992), (reach*.9, 0, h*.955),
                   (reach, 0, hood+.19*s)], np.linspace(0, 1, 13))
    b.sweep(P.NAVY, path, .037*s, "gloss", 6)
    wide = .19*s
    b.can(P.BRASS, (reach, 0, hood+.14*s), .058*s, .085*s, "brass", 8)
    b.orb(P.NAVY, (reach, 0, hood), (wide, wide, .152*s), "satin", 14, 5, half=True)
    b.can(P.BRASS, (reach, 0, hood-.03*s), wide*1.025, .032*s, "brass", 14)
    b.orb(P.OPAL, (reach, 0, hood-.045*s), (wide*.76, wide*.76, .16*s), "lit", 10, 7)
    b.can(P.NAVY_DEEP, (reach, 0, hood-.23*s), .024*s, .034*s, "satin", 6)
    return b.asset()
