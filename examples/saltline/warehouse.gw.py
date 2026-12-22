"""A transit shed with a row of roller doors facing +X."""
import palette as P
from greenware import declare
from kit import Build

PARAMS = {"width": declare.number(13., 8., 20., unit="m"), "length": declare.number(19., 10., 40., unit="m"),
          "height": declare.number(5.3, 3.5, 9., unit="m"), "doors": declare.whole(5, 1, 10)}


def build(p):
    b = Build("warehouse")
    w, long, h = p.width, p.length, p.height
    b.box("#E7D4B3", (0, 0, h/2), (w, long, h), "matte")
    b.box("#A79884", (0, 0, .18), (w+.1, long+.1, .36), "stone")
    b.box("#43698A", (0, 0, h+.19), (w+1., long+.4, .5), "satin")
    b.box("#37566E", (0, 0, h+.57), (w*.6, long+.5, .28), "satin")
    face = w/2
    bay = long/p.doors
    for i in range(p.doors):
        y = -long/2+bay*(i+.5)
        b.box(P.CANVAS_BLUE, (face+.05, y, h*.43), (.12, bay*.73, h*.63), "pane")
        b.box("#C7B493", (face+.07, y, h*.77), (.2, bay*.8, .16), "satin")
        for k in range(1, 7):
            b.box("#3B5A98", (face+.12, y, h*.12+k*h*.09), (.03, bay*.71, .04), "satin")
        b.box("#8C806E", (face+.12, y+bay*.47, h*.32), (.16, .14, h*.64), "satin")
    for i in range(int(long/2.4)):
        b.box("#2E546F", (face+.4, -long/2+1.1+i*2.4, h-.12), (.35, .12, .12), "iron")
    return b.asset()
