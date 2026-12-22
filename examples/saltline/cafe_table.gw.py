"""A round café table laid with a cup and a glass, with chairs around it."""
from math import cos, pi, sin

import palette as P
from arch import cup
from greenware import declare
from kit import Build

PARAMS = {"radius": declare.number(.32, .25, .6, unit="m"), "chairs": declare.whole(2, 0, 4)}


def chair(b, seat=.36, high=.44, back=.44):
    """A plain timber chair, its back toward +X."""
    half = seat/2
    b.box(P.TIMBER_WARM, (0, 0, high-.02), (seat, seat, .042), "satin")
    for x in (-half+.03, half-.03):
        for y in (-half+.03, half-.03):
            b.can(P.TIMBER, (x, y, 0), .016, high-.04, "satin", 6)
    for y in (-half+.035, half-.035):
        b.can(P.TIMBER_DARK, (half-.02, y, high), .016, back, "satin", 6)
    for z in (high+back*.64, high+back*.9):
        b.box("#935B3C", (half-.015, 0, z), (.03, seat, .075), "satin")


def build(p):
    b = Build("cafe_table")
    r = p.radius
    b.disc("#2A2032", (0, 0, .006), r+.4, r+.11)
    b.can("#383039", (0, 0, .002), r*.45, .045, "iron", 16)
    b.can("#342C37", (0, 0, .045), .032, .69, "iron", 9)
    b.can(P.TIMBER_WARM, (0, 0, .712), r, .055, "satin", 24)
    b.can(P.TIMBER_TOP, (0, 0, .766), r*.965, .01, "satin", 24)
    b.can(P.LIME_PALE, (r*.32, -r*.14, .776), .064, .011, "satin", 14)
    cup(b, (r*.32, -r*.14, .786))
    b.can("#C6C0BA", (-r*.36, -r*.22, .776), .029, .1, "satin", 12, top=.036)
    for k in range(p.chairs):
        a = k*2*pi/max(p.chairs, 2) if p.chairs != 2 else k*pi
        with b.at((r+.2)*cos(a), (r+.2)*sin(a), 0, turn=a*180/pi+(14 if k else -11)):
            chair(b)
    return b.asset()
