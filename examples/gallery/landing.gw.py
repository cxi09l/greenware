"""A curved teak settle with a warm opal ship lamp at the end."""
from math import pi, cos, sin

import numpy as np
from atelier import Atelier, X, Y, Z


def settle(s):
    # The long staves are steam-bent to one centre. The back splays gradually.
    arc = s.local((0, -3.816, 0), axes=(X, Z, Y))
    for i in range(5):
        r = 3.48+.114*i
        arc.band("teak", (0, .476, 0), r, r+.098, .063,
                 a0=-.411, a1=.411, div=14, tone=.84+.04*i)
    for i in range(3):
        r = 4.047+i*.032
        arc.band("teak", (0, .712+i*.147, 0), r, r+.056, .123,
                 a0=-.411, a1=.411, div=14, tone=.97-.031*i)
    for i in (-1, 0, 1):
        a = i*.342
        side = s.local((3.803*sin(a), 3.803*cos(a)-3.816, 0), yaw=-a*180/pi)
        side.box("bronze", (0, -.081, .392), (.122, .764, .112), bevel=.018)
        for sign in (-1, 1):
            side.box("bronze", (0, sign*.279-.045, .216), (.114, .135, .36), bevel=.039)
            side.lathe("gilt", [(.131,0),(.128,.048),(.074,.091)], sides=8, at=(0,sign*.279-.045,0))
        side.beam("bronze", (0, .215, .324), (0, .440, 1.132), .084, .103, along=X)
        if i:
            side.pipe("bronze", [(0,-.29,.428),(0,-.319,.641),(0,-.258,.747),
                                 (0,.105,.778),(0,.327,.836)], .041, sides=7, up=X)
            side.pipe("gilt", [(0,-.256,.754),(0,.107,.784)], .052, sides=7, up=X, caps=True)


def opal(s):
    s.lathe("verde", [(.426, 0), (.426, .12), (.369, .181), (.323, .639), (.37, .78)], 8)
    s.lathe("gilt", [(.395, .746), (.395, .843), (.338, .944)], 8)
    s.lathe("bronze", [(.331, .942), (.207, 1.106), (.134, 1.306),
                        (.094, 2.434), (.154, 2.653), (.361, 2.786)], 12)
    s.lathe("gilt", [(.144, 1.293), (.151, 1.349), (.143, 1.403)], 12)
    s.lathe("gilt", [(.372, 2.784), (.375, 2.878), (.278, 2.939)], 8)
    s.lathe("opal", [(.249, 2.939), (.375, 3.446), (.372, 3.564)], 8, faceted=True)
    for k in range(8):
        p = s.local(yaw=k*45)
        p.beam("bronze", (0, -.26, 2.894), (0, -.395, 3.564), .038, .04, along=X)
    s.lathe("bronze", [(.459, 3.552), (.454, 3.631), (.296, 3.727), (.161, 3.843),
                       (.067, 4.049)], 8, faceted=True)
    s.lathe("gilt", [(.064, 4.017), (.104, 4.117), (.033, 4.229)], 8)


def geometry():
    s = Atelier()
    settle(s)
    opal(s.local((2.291, -.044, 0)))
    s.contact(strength=.58)
    return s


def build(p):
    return geometry().finish("landing", [("bench", (0, -.152, .501), (3.263, 1.053, 1.002)),
                                          ("lamp", (2.291, -.044, 1.264), (.827, .827, 2.528))])
