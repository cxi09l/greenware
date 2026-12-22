"""A small rounded hatchback. Its nose is toward -Y.

The body is lofted from `length`, `width` and `height`; `size` scales the whole car.
"""
import numpy as np

import palette as P
from greenware import declare
from kit import Build
from motoring import body, wheel

PARAMS = {"paint": "#4D96C4", "size": declare.number(1., .6, 1.4), "length": declare.number(3.7, 3., 4.8, unit="m"),
          "width": declare.number(1.8, 1.5, 2.1, unit="m"), "height": declare.number(1.47, 1.2, 1.9, unit="m")}
GLASS, TRIM = "#33445F", "#232B3A"


class Scaled(Build):
    size = 1.

    def add(self, mat, pos, nrm, col, idx, uv=None):
        super().add(mat, np.asarray(pos, float)*self.size, nrm, col, idx, uv)


def build(p):
    b = Scaled("coupe")
    b.size = p.size
    paint = p.paint
    end, half, roof = p.length/2, p.width/2, p.height
    wheel_r = .28
    front, rear = -end+.64, end-.6
    belt = roof*.65

    def along(t):
        """A station from nose (0) to tail (1)."""
        return -end+p.length*t

    b.disc("#261E35", (0, 0, .012), half*1.45, end*1.25)
    for x in (-half+.13, half-.13):
        for y in (front, rear):
            b.disc("#16121E", (x, y, .016), .33, .52)
    # Lower body: a blunt nose, full flanks and a tucked tail.
    stations = ((0, .62, .44, .68, 2.8), (.03, .84, .31, .80, 3.4), (.12, .98, .25, .90, 4), (.3, 1, .24, .98, 4.6),
                (.62, 1, .24, 1.0, 5), (.86, .99, .25, 1.02, 4.6), (.96, .93, .31, 1.0, 3.8), (1., .78, .44, .92, 3))
    body(b, paint, [(along(t), half*w, low, high*belt, power) for t, w, low, high, power in stations])
    # Glass above the belt line, then a painted roof over it.
    glass = ((.27, .78, 1.0), (.36, .84, 1.24), (.46, .86, 1.43), (.6, .87, 1.47), (.8, .86, 1.45),
             (.9, .82, 1.3), (.945, .76, 1.08))
    body(b, GLASS, [(along(t), half*w, belt-.06, h/1.47*(roof-.07), 4.2) for t, w, h in glass], "pane")
    lid = ((.42, .76, .08, .03), (.49, .85, .1, .06), (.64, .86, .11, .08), (.8, .85, .1, .06), (.87, .79, .09, .03))
    body(b, paint, [(along(t), half*w, roof-.09-thick*.4, roof-.09+crown, 3.5) for t, w, thick, crown in lid])
    for s in (-1, 1):
        x = s*half
        # Pillars lean in with the glass and end inside the body below and the roof above.
        b.rod(paint, (x*.79, along(.265), belt-.07), (x*.77, along(.43), roof-.09), .038, "gloss", 6, caps=False)
        b.rod(paint, (x*.85, along(.615), belt-.07), (x*.81, along(.61), roof-.07), .038, "gloss", 6, caps=False)
        b.rod(paint, (x*.82, along(.93), belt-.09), (x*.74, along(.855), roof-.1), .052, "gloss", 8, caps=False)
        b.box(TRIM, (x*.99, (front+rear)/2, .34), (.035, rear-front-.72, .1), "satin")
        for t in (.355, .615, .775):
            b.box(TRIM, (x*1.003, along(t), .72), (.006, .012, .5), "matte")
        for t in (.57, .73):
            b.box("#DCD6CC", (x*1.01, along(t), .86), (.02, .14, .032), "brass")
        b.box(TRIM, (x*.94, along(.3), 1.04), (.34*half, .05, .04), "satin")  # the mirror's arm, out from the glass
        b.orb(paint, (x*1.12, along(.3), 1.075), (.1, .07, .062), "gloss", 8, 5)
        for y in (front, rear):
            b.hoop(TRIM, (x*.98, y, wheel_r), wheel_r+.075, .045, (1, 0, 0), "satin", 14, 4)
            wheel(b, x*.88, y, wheel_r, .2, s)
        # Lamps: warm at the nose; red rounds in pale bezels at the tail.
        b.orb("#FFF0C2", (x*.58, -end+.035, .66), (.14, .05, .09), "lit", 8, 5)
        b.hoop("#D7D4CE", (x*.58, -end+.015, .66), .115, .018, (0, -1, 0), "brass", 10, 3, .7)
        b.orb("#D5393E", (x*.69, end-.025, .79), (.125, .05, .12), "lit", 8, 5)
        b.hoop("#F8D8BA", (x*.69, end-.005, .79), .118, .022, (0, 1, 0), "satin", 10, 3)
        b.orb("#FFCF8A", (x*.69, end+.02, .73), (.035, .012, .028), "lit", 8, 4)
    for y, ahead, plate in ((-end+.01, -1, .45), (end-.015, 1, .6)):
        b.box("#2D3544", (0, y, .45), (p.width-.38, .1, .17), "satin")
        b.box("#C3C7CE", (0, y+ahead*.035, .5), (p.width-.5, .05, .035), "iron")
        b.box("#F6E8D0", (0, y+ahead*.055, plate), (.42, .014, .16), "matte")
        for j in range(4):
            b.box("#3F4054", (-.12+.08*j, y+ahead*.064, plate), (.028, .006, .08), "satin")
    b.orb("#DBC8AE", (0, end+.012, .84), (.05, .026, .05), "brass", 6, 4)
    b.box("#DC463E", (0, along(.87), roof-.08), (.42, .06, .045), "lit")
    b.box("#2F2F3A", (0, -end-.008, .66), (.5, .02, .13), "iron")
    for k in range(3):
        b.box("#9A9CA4", (0, -end-.022, .62+k*.04), (.46, .006, .012), "iron")
    b.rod("#2F303A", (-.36, end-.07, belt-.01), (.27, end-.12, belt+.11), .013, "satin", 5)
    b.rod("#2F303A", (.06, along(.27), belt+.02), (-.46, along(.31), belt+.15), .012, "satin", 5)
    return b.asset()
