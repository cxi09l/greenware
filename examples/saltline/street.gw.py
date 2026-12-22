"""The high street: worn asphalt, limestone pavements, kerbs, markings and the ground below.

World coordinates. Place it at the origin.
"""
import numpy as np

import palette as P
from arch import pick
from greenware import declare
from kit import Build
from layout import CROSSINGS, CURB, END, FAR_CURB, PITCH, ROAD_DROP, ROAD_START, fall, heading, swing

PARAMS = {"flag": declare.number(.66, .4, 1.4, unit="m"), "seed": 27}
START, BED = -13.6, "#8D766D"
WEST_EDGE, EAST_EDGE = -6.8, 17.1


def build(p):
    b = Build("street")
    rng = np.random.default_rng(p.seed)

    def at(u, y, h=0.):
        return (u+swing(y), y, fall(y)+h)

    def strip(colour, u0, u1, y0, y1, h=0., mat="stone"):
        u0, u1 = min(u0, u1), max(u0, u1)
        b.quad(colour, at(u0, y0, h), at(u1, y0, h), at(u1, y1, h), at(u0, y1, h), mat)

    def paving(u0, u1, y0, y1, lift, width):
        """A row of flags of random width across one course."""
        u = u0
        while u < u1-.02:
            v = min(u1, u+width*float(rng.uniform(.72, 1.34)))
            if u1-v < width*.45:
                v = u1
            strip(pick(rng, P.FLAGSTONES), u+.004, v-.004, y0+.004, y1-.004, lift)
            u = v

    # The head of the street: paving carried right across, with a kerb where the road begins.
    y = START
    while y < ROAD_START-1e-6:
        z = min(ROAD_START, y+.62)
        strip(BED, WEST_EDGE, EAST_EDGE, y, z, -.012)
        paving(-5.8, CURB-.002, y, z, 0., p.flag)
        paving(CURB, FAR_CURB, y, z, 0., p.flag)
        paving(FAR_CURB+.002, 15., y, z, 0., p.flag)
        y = z
    b.quad("#B89078", at(FAR_CURB, ROAD_START, -ROAD_DROP-.022), at(CURB, ROAD_START, -ROAD_DROP-.022),
           at(CURB, ROAD_START, -.001), at(FAR_CURB, ROAD_START, -.001), "stone")
    strip(P.KERB, CURB, FAR_CURB, ROAD_START, ROAD_START+.26, -ROAD_DROP+.004)

    y, course = ROAD_START, 0
    while y < END-1e-6:
        length = .62 if y < 18 else 1.25 if y < 46 else 2.5 if y < 96 else 5.
        z = min(END, y+length)
        near, close = y < 52, y < 26
        road = -ROAD_DROP
        strip(P.ASPHALT, CURB, FAR_CURB, y, z, road, "road")
        # The bed shows through as the joints between flags.
        level = -2.7 < y < 1.2
        strip(BED if near else "#D5BBAF", WEST_EDGE, CURB-.002, y, z, -.021 if level else -.012)
        strip("#D1B2A0", FAR_CURB+.002, EAST_EDGE, y, z, -.01)
        if near:
            wide = p.flag if close else p.flag*1.6
            paving(-5.8, CURB-.43, y, z, 0., wide)
            paving(FAR_CURB+.38, 15., y, z, 0., wide)
        for kerb, out in ((CURB, 1), (FAR_CURB, -1)):
            # Coping stones along the edge, and the riser down to the road.
            if near:
                strip(pick(rng, ("#E4C4B1", "#F2D6BC", "#EFCFB7", "#D9B4A3")), kerb-out*.42, kerb-out*.004,
                      y+.005, z-.005, 0.)
            lo, hi = (y, z) if out > 0 else (z, y)
            b.quad("#B89078", at(kerb, lo, road-.022), at(kerb, hi, road-.022), at(kerb, hi, -.003),
                   at(kerb, lo, -.003), "stone")
            strip(P.KERB, kerb, kerb+out*.26, y+.008, z-.008, road+.004)
            strip(P.ROAD_PAINT, kerb+out*.33, kerb+out*.385, y, z, road+.007)
            if near:
                strip("#7C6259", kerb-out*.075, kerb-out*.012, y, z, .003)  # the drain channel
            if close:
                # Cast bars across the channel, and a ribbed warning band inside it.
                q = y+.05
                while q < z-.02:
                    strip("#D9B076", kerb-out*.07, kerb-out*.018, q, q+.028, .008, "iron")
                    q += .11
                # A continuous yellow warning band with two rows of raised ribs.
                strip("#E9A93C", kerb-out*.31, kerb-out*.11, y, z, .006)
                for u in (.16, .26):
                    strip("#FFD067", kerb-out*(u+.022), kerb-out*(u-.022), y+.006, z-.006, .011)
        if y > 4.:
            mid = (CURB+FAR_CURB)/2
            strip(P.LINE_YELLOW, mid-.052, mid-.008, y, z, road+.007)
            if course % 5 < 3:
                strip("#FDF0D8", mid+.008, mid+.07, y, z, road+.009)
        if close and course % 5 == 1:
            yy = (y+z)/2
            for u in (CURB+.14, FAR_CURB-.14):
                with b.at(u+swing(yy), yy, fall(yy)-ROAD_DROP+.009, turn=heading(yy), pitch=-PITCH):
                    b.box("#36313E", (0, 0, 0), (.23, .42, .01), "iron")
                    for k in range(6):
                        b.box("#726472", (0, -.165+k*.066, .007), (.21, .017, .007), "iron")
        for c in CROSSINGS:
            y0, y1 = max(y, c), min(z, c+2.8)
            if y1-y0 > 1e-3:
                u = CURB+.36
                k = 0
                while u < FAR_CURB-.6:
                    strip("#F8E3D4" if k % 3 == 1 else P.ROAD_PAINT, u, u+.38, y0, y1, road+.012)
                    u, k = u+.61, k+1
        y, course = z, course+1

    # The ground the terraces stand on, in ten metre steps.
    y = -22.
    while y < END+1:
        high = fall(y+10)-.1
        for u, wide in ((WEST_EDGE-2.2, 13.2), (EAST_EDGE+.9, 14.2)):
            b.box("#B2907E" if u < 0 else "#BBA08D", (u+swing(y+5), y+5.05, high-7), (wide, 10.08, 14), "far")
        y += 10
    return b.asset()
