"""Hulls, cargo boxes and deck furniture for the harbour. Boats point their bows toward +X."""
import numpy as np

import palette as P
from kit import lin, mixed

# Hull plan, stern to stem: share of length, share of half beam, extra sheer (share of freeboard).
SHIP = ((-.5, .74, .07), (-.46, .9, .03), (-.38, .99, 0), (-.2, 1, 0), (.05, 1, 0), (.22, .97, 0),
        (.33, .86, .03), (.4, .7, .08), (.45, .5, .13), (.48, .3, .18), (.5, .05, .21))
YACHT = ((-.5, .72, .03), (-.4, .93, 0), (-.22, 1, -.01), (0, 1, .01), (.17, .95, .06), (.3, .8, .13),
         (.4, .57, .2), (.47, .31, .27), (.5, .04, .31))


def hull(b, length, beam, freeboard, paint, plan=YACHT, draught=.42, sheer_stripe="#EFE1D0", bottom=P.ANTIFOUL):
    """A round-bilged hull with a sheer line. Returns deck(x) -> (half beam, height)."""
    xs, halves, sheers = np.array(plan, float).T
    n = (len(xs)-1)*4+1
    u = np.interp(np.linspace(0, len(xs)-1, n), np.arange(len(xs)), xs)
    half = np.interp(u, xs, halves)*beam/2
    top = freeboard*(1+np.interp(u, xs, sheers))
    stripe, body, keel = lin(sheer_stripe), lin(paint), lin(bottom)
    # One side of a section from the rail down to the keel: (share of half beam, height, colour).
    side = [(1.0, 1.0, body), (.995, .9, body), (.995, .9, stripe), (.988, .81, stripe), (.988, .81, body),
            (.955, .47, body), (.915, .19, body), (.915, .19, stripe), (.9, .13, stripe), (.9, .13, keel),
            (.82, -.06, keel), (.52, -draught*.8, keel), (0.0, -draught, keel)]
    ring = side+[(-w, h, c) for w, h, c in side[-2::-1]]
    lattice = np.zeros((n, len(ring), 3))
    colour = np.zeros((n, len(ring), 3))
    for i in range(n):
        rake = max(0., (u[i]-.34)/.16)
        for k, (w, h, c) in enumerate(ring):
            under = 1-max(h, 0)
            lattice[i, k] = (u[i]*length-rake*under*length*.045, w*half[i]*(1-rake*under*.45),
                             h*top[i] if h > 0 else h*freeboard)
            colour[i, k] = c
    b.grid(colour, lattice, "satin", smooth=False)
    b.polys(paint, [lattice[0]], "satin")
    b.polys(paint, [lattice[-1][::-1]], "satin")
    for i in range(n-1):
        a, c = lattice[i], lattice[i+1]
        drop = (0, 0, .012)
        b.quad("#C7AD92", a[-1]-drop, c[-1]-drop, c[0]-drop, a[0]-drop, "satin")

    def deck(x):
        s = x/length
        return float(np.interp(s, u, half)), float(np.interp(s, u, top))

    return deck


def guard_rail(b, deck, x0, x1, height=.6, step=1., inset=.12, radius=.02, colour=P.SHIP_WHITE):
    count = max(1, round((x1-x0)/step))
    xs = np.linspace(x0, x1, count+1)
    for s in (-1, 1):
        rows = {1.0: [], .55: []}
        for x in xs:
            w, z = deck(x)
            foot = np.array((x, s*(w-inset), z))
            b.rod(colour, foot, foot+(0, 0, height), radius, "satin", 4, caps=False)
            for share, line in rows.items():
                line.append(foot+(0, 0, height*share))
        for share, line in rows.items():
            b.sweep(colour, line, radius*(1. if share == 1 else .65), "satin", 4, caps=False)


def bollard(b, at, height=.68):
    x, y, z = at
    b.can(P.NAVY_DEEP, (x, y, z), height*.42, height*.16, "iron", 8)
    b.can(P.NAVY, (x, y, z), height*.23, height, "iron", 8)
    b.can(P.OCHRE, (x, y, z+height*.88), height*.35, height*.18, "satin", 8)


def cleat(b, at):
    x, y, z = at
    b.can(P.STEEL, (x, y, z-.13), .05, .13, "iron", 7)
    b.box(P.STEEL, (x, y, z+.015), (.26, .075, .06), "iron")


def container(b, paint, length=6.06, width=2.42, height=2.45, faces=(-1, 1), pitch=.56):
    """A corrugated cargo box on z=0, centred in plan. `faces` are the long sides that get ribs and marks."""
    dark = mixed(paint, "#231C26", .45)
    b.box(paint, (0, 0, height/2), (length-.07, width-.12, height-.1), "satin")
    for z in (.048, height-.048):
        for s in (-1, 1):
            b.box(dark, (0, s*(width/2-.05), z), (length, .08, .09), "satin")
            b.box(dark, (s*(length/2-.05), 0, z), (.09, width-.1, .09), "satin")
    for x in (-1, 1):
        for y in (-1, 1):
            b.box(dark, (x*(length/2-.047), y*(width/2-.047), height/2), (.095, .095, height), "satin")
    ribs = int((length-.3)/pitch)
    step = (length-.3)/ribs
    lo, hi = .095, height-.095
    for s in faces:
        inner, outer = s*(width/2-.062), s*(width/2-.01)
        for i in range(ribs):
            x = -length/2+.15+step*(i+.5)
            a, c, d, e = x-step*.34, x-step*.17, x+step*.17, x+step*.34
            quads = [[(a, inner, lo), (c, outer, lo), (c, outer, hi), (a, inner, hi)],
                     [(c, outer, lo), (d, outer, lo), (d, outer, hi), (c, outer, hi)],
                     [(d, outer, lo), (e, inner, lo), (e, inner, hi), (d, outer, hi)]]
            b.polys(paint, quads if s < 0 else [q[::-1] for q in quads], "satin")
        b.box("#E4D9C2", (-length*.27, s*(width/2+.002), height*.65), (.8, .008, .4), "matte")
        b.box(dark, (-length*.26, s*(width/2+.009), height*.645), (.5, .008, .1), "matte")
    for x in (-1, 1):
        for k in range(4):
            y = -width*.34+k*width*.227
            b.rod("#B3ACAA", (x*(length/2-.006), y, .14), (x*(length/2-.006), y, height-.14), .025, "iron", 4, caps=False)
            b.box("#655250", (x*(length/2+.012), y-.09, height*.33), (.028, .22, .065), "satin")


def life_ring(b, at, radius=.26, axis=(0, -1, 0)):
    """A red ring with four white bands, facing along `axis` (X or Y)."""
    b.hoop(P.SIGNAL, at, radius, radius*.23, axis, "satin", 12, 4)
    centre = np.asarray(at, float)
    across = np.array((1., 0, 0)) if abs(axis[1]) > .5 else np.array((0, 1., 0))
    for k in range(4):
        a = k*np.pi/2+np.pi/4
        out = across*np.cos(a)+np.array((0, 0, 1.))*np.sin(a)
        b.hoop(P.SHIP_WHITE, centre+out*radius, radius*.235, radius*.035, np.cross(out, axis), "matte", 6, 3)


class Sized:
    """Mixed into a Build so a whole boat or prop scales from its origin."""
    size = 1.

    def add(self, mat, pos, nrm, col, idx, uv=None):
        super().add(mat, np.asarray(pos, float)*self.size, nrm, col, idx, uv)
