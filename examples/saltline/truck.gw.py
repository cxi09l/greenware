"""A short delivery truck loaded with produce crates. Its cab is toward -Y."""
import numpy as np

import palette as P
from greenware import declare
from kit import Build
from motoring import body, wheel

PARAMS = {"size": declare.number(.87, .6, 1.3), "bed": declare.number(2.2, 1.6, 3.2, unit="m"),
          "paint": "#F9E6CB"}
CHASSIS, TRIM = "#3F3540", "#A7AEB9"


class Scaled(Build):
    size = 1.

    def add(self, mat, pos, nrm, col, idx, uv=None):
        super().add(mat, np.asarray(pos, float)*self.size, nrm, col, idx, uv)


def build(p):
    b = Scaled("truck")
    b.size = p.size
    paint, bed = p.paint, p.bed
    wide, cab = 1.6, 1.4
    nose = -(cab+bed)/2
    back = nose+cab
    tail = back+bed
    axles = (nose+.52, tail-.5)
    b.disc("#261E35", (0, 0, .012), wide*.78, (cab+bed)*.64)
    for x in (-.73, .73):
        for y in axles:
            b.disc("#16121E", (x, y, .016), .34, .54)
    b.box(CHASSIS, (0, 0, .39), (wide-.08, cab+bed-.1, .24), "satin")
    # A rounded cab: painted lower shell, glass above, a roof cap.
    mid = nose+cab/2
    body(b, paint, [(nose, .7, .42, .9, 5), (nose+.08, .79, .34, 1.0, 6), (back-.08, .8, .34, 1.02, 7),
                    (back-.02, .76, .38, 1.0, 6)])
    b.hexa("#28384E", [(-.74, nose+.07, 1.0), (.74, nose+.07, 1.0), (.74, back-.1, 1.0), (-.74, back-.1, 1.0)],
           [(-.69, nose+.2, 1.56), (.69, nose+.2, 1.56), (.69, back-.12, 1.56), (-.69, back-.12, 1.56)], "pane")
    body(b, "#FFF1D8", [(nose+.14, .66, 1.55, 1.63, 3), (nose+.26, .73, 1.545, 1.68, 4),
                        (back-.2, .73, 1.545, 1.68, 4), (back-.08, .67, 1.55, 1.63, 3)])
    for s in (-1, 1):
        for y in (nose+.13, mid+.06, back-.13):
            b.rod(paint, (s*.745, y, .98), (s*.695, y+(.12 if y < mid else 0), 1.57), .036, "gloss", 6)
        b.box("#70747F", (s*(wide/2+.004), mid+.2, .84), (.016, .18, .034), "brass")
        for y in (nose+.3, back-.16):
            b.box(CHASSIS, (s*(wide/2+.003), y, .7), (.006, .012, .52), "matte")
        b.rod("#28232E", (s*.7, nose+.22, 1.02), (s*.93, nose+.16, 1.17), .03, "iron", 6)  # arm, out of the cab
        b.box("#3F3841", (s*.95, nose+.16, 1.2), (.09, .12, .19), "satin")
        b.orb("#FFF0C2", (s*.52, nose-.004, .7), (.12, .035, .07), "lit", 8, 5)
        # Bed sides with their hinges and tail lamps.
        b.box(paint, (s*(wide/2-.03), back+bed/2+.02, .85), (.055, bed-.06, .38), "gloss")
        for k in range(3):
            b.box("#D8C0A2", (s*(wide/2), back+.28+k*(bed-.56)/2, .85), (.014, .05, .37), "satin")
        b.box("#853F33", (s*.57, tail+.035, .5), (.33, .03, .12), "satin")
        b.box("#F0422F", (s*.59, tail+.056, .5), (.25, .018, .095), "lit")
        b.box("#FFCB80", (s*.485, tail+.068, .5), (.065, .012, .085), "lit")
        for y in axles:
            wheel(b, s*.73, y, .315, .2, s)
            b.box(CHASSIS, (s*.79, y, .665), (.09, .78, .045), "satin")
        b.can("#857B7A", (s*.64, back+.06, .8), .027, .8, "iron", 8)
    b.box(paint, (0, back+bed/2, .65), (wide-.02, bed, .17), "gloss")
    b.box(paint, (0, tail-.028, .85), (wide-.03, .052, .38), "gloss")
    for z in (.73, .83, .93, 1.035):
        b.box("#FFF1D8", (0, tail+.004, z), (wide, .02, .022), "satin")
    b.box("#5C6676", (0, tail+.035, .46), (.43, .014, .18), "iron")
    b.box("#FDE8C4", (0, tail+.047, .46), (.39, .01, .135), "matte")
    b.box(TRIM, (0, tail+.02, .4), (wide+.04, .09, .12), "satin")
    b.box("#39404A", (0, nose-.02, .47), (wide-.02, .1, .2), "satin")
    b.box("#B5A495", (0, back+.06, 1.6), (wide-.28, .055, .05), "iron")
    for x in (-.32, 0, .32):
        b.can("#A3A4AA", (x, back+.06, .9), .016, .7, "iron", 6)
    # Crates of produce, three rows of three.
    rows = 3
    depth = (bed-.24)/rows
    for x, colour in ((-.49, "#43638F"), (0, "#C97431"), (.49, "#F49A35")):
        for j in range(rows):
            y = back+.18+depth*(j+.5)
            b.box(colour, (x, y, .975), (.44, depth-.07, .48), "satin")
            for k in range(4):
                b.box("#664244", (x-.144+k*.096, y+depth/2-.032, 1.12), (.058, .006, .066), "matte")
            b.box("#E3AC66", (x, y, 1.228), (.455, depth-.055, .03), "satin")
    for z in (1.1, 1.22):
        b.box("#544148", (0, tail-.09, z), (wide-.1, .02, .022), "iron")
    return b.asset()
