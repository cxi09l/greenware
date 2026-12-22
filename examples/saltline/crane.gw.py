"""A red ship-to-shore gantry crane with its boom raised.

The boom reaches toward +Y and the machinery house hangs toward -Y. Origin on
the quay, midway between the rails.
"""
import numpy as np

import palette as P
from greenware import declare
from kit import Build

PARAMS = {"gauge": declare.number(6.6, 5., 10., unit="m"), "girder": declare.number(12.9, 9., 18., unit="m"),
          "apex": declare.number(24.2, 18., 32., unit="m"), "outreach": declare.number(14., 9., 20., unit="m"),
          "boom_height": declare.number(23.6, 14., 32., unit="m")}


def build(p):
    b = Build("crane")
    half, G, A, reach, tip_z = p.gauge/2, p.girder, p.apex, p.outreach, p.boom_height
    fy, back, heel_y = 3.7, -8., 2.4
    paint, deep, light = P.CRANE_RED, P.CRANE_DEEP, P.CRANE_LIGHT

    def beam(y, z, colour=paint, size=.45):
        b.box(colour, (0, y, z), (p.gauge+.56, size*.95, size), "satin")

    for s in (-1, 1):
        x = s*half
        # Sill on two bogie sets, buffers and counterweights.
        b.box(deep, (x, 0, 1.05), (.86, 2*fy+.7, 1.2), "satin")
        for e in (-1, 1):
            for k in range(3):
                y = e*(fy-.2-k*1.05)
                b.rod("#1D232F", (x-.3, y, .36), (x+.3, y, .36), .36, "iron", 12)
            b.box(P.NAVY, (x, e*(fy-1.25), .66), (.95, 2.7, .28), "iron")
            b.box(P.OCHRE, (x, e*(fy+.42), .75), (.5, .14, .3), "satin")
        for k in range(5):
            y = fy-.3-k*(2*fy-.6)/4
            b.box(P.NAVY, (x, y, 1.84), (.98, 1.15, .4), "iron")
            b.box(P.OCHRE, (x, y, 2.06), (1.0, .86, .1), "satin")
        # Tapered legs with painted bands, and a diagonal in each side frame.
        for e in (-1, 1):
            low, high = np.array((x, e*fy, .5)), np.array((x*.73, e*heel_y, G+1.1))
            b.rod(paint, low, high, .39, "satin", 12, end=.33)
            for t0, t1 in ((.135, .21), (.22, .245)):
                b.rod(P.SHIP_CREAM, low+(high-low)*t0, low+(high-low)*t1, .398, "satin", 12, end=.392)
            b.rod(deep, (x, e*fy, 2.), (x*.73, -e*heel_y, G*.71), .14, "satin", 8)
        # Girder, A frame, boom and its stays.
        length = fy*2+6.6
        b.box(paint, (x, (heel_y+back)/2+1.4, G), (.5, length, .86), "satin")
        b.box(light, (x, (heel_y+back)/2+1.4, G+.48), (.46, length, .1), "satin")
        apex = np.array((x, .6, A))
        b.rod(paint, (x, 1.95, G), apex, .36, "satin", 10)
        b.rod(paint, (x, -heel_y, G), apex, .3, "satin", 10)
        heel, tip = np.array((x, heel_y, G+.1)), np.array((x, reach, tip_z))
        b.rod(paint, heel, tip, .42, "satin", 12, end=.37)
        lift = np.array((0, 0, .82))
        b.rod(paint, heel+lift, tip+lift, .16, "satin", 8)
        bays = 9
        for i in range(bays+1):
            at = heel+(tip-heel)*(i/bays)
            b.rod(light, at, at+lift, .072, "satin", 6)
            if i < bays:
                b.rod(deep, at, heel+(tip-heel)*((i+1)/bays)+lift, .082, "satin", 6)
        b.rod(P.INK, apex, (x, back, G), .09, "iron", 6)
        b.rod(deep, apex, (x, back-.1 if back > 0 else reach*.58, A*.772), .11, "iron", 6)
        b.rod(deep, apex, (x, reach, tip_z+.3), .12, "iron", 6)
        b.rod(P.NAVY, (s*(half+.01), .57, A-.05), (s*(half+.01), reach*.86, tip_z*.92), .068, "iron", 5)
        for y, z, r in ((0, G+.8, .45), (-heel_y, G+1.15, .45), (.62, A+.18, .45), (reach, tip_z+.55, .36)):
            b.rod(P.NAVY, (s*(half-.14), y, z), (s*(half+.2), y, z), r, "iron", 18)
            b.rod(P.OCHRE, (s*(half+.2), y, z), (s*(half+.28), y, z), r*.6, "satin", 14)
        b.rod(deep, (s*half*.8, -heel_y-.95, 4.6), (-s*half*.8, -heel_y, G-.9), .105, "satin", 8)
        b.rod(deep, (s*half*.9, reach, tip_z+.2), (-s*half*.9, reach*.43, A*.686), .082, "satin", 6)
    for y, z in ((fy-.05, 2.), (-fy+.05, 2.), (-heel_y, G-.9), (heel_y, G-.9), (.6, A-.08), (reach, tip_z+.28),
                 (back+.1, G)):
        beam(y, z)
    # Machinery house: walls, a window band, roof, side galleries.
    hy, long, wide, hz = -4.4, 4.6, p.gauge*.88, G+1.65
    b.box("#ECE4D8", (0, hy, hz), (wide, long, 2.7), "matte")
    b.box("#3D5678", (0, hy-long/2-.02, hz+.18), (wide+.08, .2, .72), "pane")
    for i in range(6):
        b.box(P.SHIP_CREAM, (-wide*.45+i*wide*.18, hy-long/2-.14, hz+.18), (.1, .07, .8), "satin")
    b.box(P.SHIP_WHITE, (0, hy, hz+1.5), (wide+.42, long+.22, .26), "satin")
    for z in (hz-1.5, hz+.92):
        b.box(deep, (0, hy-long/2-.1, z), (wide+.2, .13, .17), "satin")
    for s in (-1, 1):
        x = s*(wide/2+.02)
        b.box("#35506A", (x, hy-.3, hz+.14), (.12, long*.73, .8), "pane")
        for i in range(4):
            b.box(P.SHIP_CREAM, (x+s*.08, hy+1.15-i*.9, hz+.13), (.1, .12, .88), "satin")
        walk = s*(wide/2+.52)
        for z in (hz-1.2, hz-.68):
            b.box(P.SHIP_CREAM, (walk, hy-.45, z), (.065, long+.7, .06), "iron")
        for i in range(6):
            y = hy+2.1-i*1.04
            b.rod(P.SHIP_CREAM, (walk, y, hz-1.5), (walk, y, hz-.65), .03, "iron", 5)
        b.box(P.NAVY, (walk-s*.1, hy-.4, hz-1.52), (.76, long+1.1, .12), "iron")
        b.box("#FFE9B1", (s*wide*.56, hy-long/2-.16, hz+1.55), (.55, .1, .34), "lit")
        b.box(P.SHIP_CREAM, (s*wide*.56, hy-long/2-.07, hz+1.55), (.74, .12, .54), "satin")
        b.can(P.STEEL, (s*1.2, hy+.3, hz+1.55), .135, 1., "iron", 8)
    # Trolley with hoist ropes, spreader and the driver's cab.
    b.box("#FCAD57", (0, heel_y, G-.95), (3.7, 1.4, .55), "satin")
    rope = G-4.4
    for x in (-1.3, 1.3):
        b.rod(P.INK, (x, heel_y, G-1.2), (x, heel_y, rope), .055, "iron", 6)
        b.rod(P.INK, (x, heel_y, G-.7), (x*1.9, heel_y, G-.3), .1, "iron", 6)
    b.box("#C6A16A", (0, heel_y, rope-.15), (3.4, 1.48, .32), "satin")
    for x in (-1.55, 1.55):
        b.box(P.NAVY, (x, heel_y, rope-.4), (.22, 1.55, .18), "iron")
    cx, cy, cz = -half*.68, -6.1, G-1.45
    b.box(paint, (cx, cy, cz), (1.7, 1.75, 1.65), "satin")
    b.box("#35506A", (cx, cy-.27, cz+.17), (1.82, 1.5, .85), "pane")
    b.box(P.SHIP_CREAM, (cx, cy-.23, cz+.58), (1.88, 1.6, .11), "satin")
    b.rod(paint, (cx, cy+.5, cz+.8), (cx-.4, cy+1.7, G+.1), .09, "satin", 6)
    # A caged ladder up one landward leg.
    lx, ly = -half-.42, -fy+1.05
    top = G-2.6
    for s in (-.32, .32):
        b.rod(P.STEEL, (lx+s, ly, 2.6), (lx+s, ly, top), .04, "iron", 6)
    for i in range(int((top-2.8)/.45)):
        b.rod("#D5D7D2", (lx-.32, ly, 2.85+i*.45), (lx+.32, ly, 2.85+i*.45), .022, "iron", 5)
    for i in range(5):
        b.hoop(P.OCHRE, (lx, ly-.22, 4.+i*1.15), .36, .022, (0, 0, 1), "iron", 16, 4)
    b.box("#E35842", (lx+.05, ly-.1, top+.1), (1.2, 1.9, .22), "satin")
    return b.asset()
