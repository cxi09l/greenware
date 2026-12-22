"""Building parts shared across the town: rails, blinds, shop fronts, piers and lamps.

Each function draws into a `Build` with the part's own origin, front toward -Y.
Sizes are arguments, so a wider shop or a taller rail needs no other change.
"""
from math import atan2, degrees, hypot, pi, sin

import numpy as np

import palette as P
from kit import mixed

BOTTLES = ("#44383C", "#A88251", "#1D5760", "#AC5D39", "#74433C", "#B8A78C", "#66745A", "#D07A49")


def pick(rng, colours):
    return colours[int(rng.integers(len(colours)))]


# ---------------------------------------------------------------- ironwork

def rail(b, width, height=.8, bay=.8, gap=.15, fine=True, at=(0, 0, 0), turn=0.):
    """A balcony railing from -width/2 to width/2: posts every `bay`, balusters `gap` apart between them."""
    with b.at(*at, turn=turn):
        bays = max(1, round(width/bay))
        span = width/bays
        for i in range(bays+1):
            x = -width/2+i*span
            b.box(P.TEAL_DEEP, (x, 0, height/2), (.042, .042, height), "satin")
            if fine:
                b.box(P.TEAL_DEEP, (x, 0, .045), (.085, .085, .09), "iron")
                b.box(P.BRASS, (x, 0, height+.052), (.05, .05, .03), "brass")
        inner = max(1, round(span/(gap if fine else gap*1.5))-1)
        for i in range(bays):
            for k in range(1, inner+1):
                x = -width/2+span*(i+k/(inner+1))
                b.box(P.TEAL, (x, 0, height*.52), (.021, .021, height*.76), "satin")
                if fine and k % 2:
                    b.box(P.BRASS, (x, 0, height*.79), (.03, .03, .045), "brass")
        for z, deep in ((height*.14, .036), (height*.88, .034), (height, .062)):
            b.box(P.TEAL, (0, 0, z), (width+.03, deep, deep), "satin")
        if fine:
            b.box(P.TEAL_GLINT, (0, -.034, height+.012), (width+.03, .007, .012), "satin")


# ---------------------------------------------------------------- blinds

def awning(b, width, fall=.75, reach=1.1, colour=P.CANVAS_BLUE, fine=True, flounce=.14, stripe=True):
    """A canvas blind from the wall at z=0, dropping `fall` as it reaches `reach` toward -Y."""
    half = width/2
    if not fine:
        b.quad(colour, (-half, -reach, -fall), (half, -reach, -fall), (half, 0, 0), (-half, 0, 0), "sail")
        b.quad(colour, (-half, -reach-.006, -fall-flounce), (half, -reach-.006, -fall-flounce),
               (half, -reach-.006, -fall), (-half, -reach-.006, -fall), "sail")
        b.box(P.INK, (0, -reach-.02, -fall-flounce), (width, .022, .022), "satin")
        if stripe:
            b.box(P.CANVAS_PALE, (width*.06, -reach/2, -fall/2+.03), (.05, hypot(reach, fall)*.96, .012), "sail",
                  pitch=degrees(atan2(fall, reach)))
        return
    panels = max(4, round(width/.42))
    cols = panels*4+1
    x = np.linspace(-half, half, cols)
    seam = np.abs(np.sin((x+half)/width*panels*pi))  # 0 at the ribs, 1 mid panel

    def cloth(u, t, lift=0.):
        """A point on the canvas: `u` metres across, `t` from wall (0) to front bar (1)."""
        belly = np.abs(np.sin((u+half)/width*panels*pi))
        z = -fall*t-.055*np.sin(pi*t)-.022*belly*np.sin(pi*t*.9)+lift
        return np.stack([u, -reach*t+0*u, z], axis=-1)

    rows = np.linspace(1, 0, 4)
    surface = np.stack([cloth(x, v+0*x) for v in rows])
    tone = np.array([mixed(colour, P.CANVAS_TRIM, .16*(1-s)) for s in seam])
    b.grid(np.broadcast_to(tone, (len(rows), cols, 3)).copy(), surface, "sail")
    front = surface[0]
    scallop = flounce*(.82+.18*seam)
    hem = front-np.stack([0*x, .008+0*x, scallop], axis=-1)
    lip = front-np.stack([0*x, .006+0*x, 0*x+.004], axis=-1)
    b.grid(np.broadcast_to(tone, (2, cols, 3)).copy(), np.stack([lip, hem]), "sail")
    for colour_of, edge in ((P.CANVAS_TRIM, lip), (P.NAVY_DEEP, hem)):
        band = np.stack([edge-(0, .006, -.006), edge-(0, .006, .01)])
        b.grid(colour_of, band, "sail", smooth=False)
    for s in (-1, 1):
        e = s*half
        side = [(e, 0, 0), (e, -reach, -fall), (e, 0, -fall)]
        b.polys(mixed(colour, P.NAVY_DEEP, .35), [side if s > 0 else side[::-1]], "canvas")
        b.rod(P.INK, (e-s*.05, -.04, -fall-.4), (e-s*.05, -reach+.08, -fall-.03), .021, "iron", 6)
        b.rod(P.INK, (e-s*.05, 0, -fall-.03), (e-s*.05, -reach-.02, -fall-.03), .022, "iron", 6)
    if stripe:
        # A bent pair of pale lines painted across the cloth.
        path = ((-width*.17, .02), (width*.015, .5), (-width*.012, .56), (width*.075, .98))
        for offset, weight in ((-.07, .03), (.07, .015)):
            for (u0, t0), (u1, t1) in zip(path, path[1:]):
                n = 4 if abs(t1-t0) > .2 else 2
                s = np.linspace(0, 1, n)
                u, t = u0+(u1-u0)*s+offset, t0+(t1-t0)*s
                b.grid(P.CANVAS_PALE, np.stack([cloth(u+weight, t, .016), cloth(u-weight, t, .016)]), "sail")
        for dx, w in ((.075, .075), (.135, .03)):
            b.box(P.CANVAS_PALE, (width*dx, -reach-.026, -fall-flounce*.45), (w, .012, flounce*1.05), "sail",
                  roll=9)


# ---------------------------------------------------------------- masonry

def pier(b, width, height, depth, rng, course=.7, pins=True):
    """A column of dressed stone in courses of `course` metres. Its back face is at y=0."""
    rows = max(1, round(height/course))
    cols = max(1, round(width/.9))
    b.box(P.LIME_SHADE, (0, -depth/2, height/2), (width, depth, height), "stone")
    cw, rh = width/cols, height/rows
    for j in range(rows):
        for i in range(cols):
            x, z = -width/2+cw*(i+.5), rh*(j+.5)
            b.box(pick(rng, P.ASHLAR), (x, -depth-.005, z), (cw-.012, .06, rh-.012), "stone")
            if pins:
                for s in (-1, 1):
                    px, pz = x+s*(cw/2-.07), z+rh/2-.07
                    b.rod(P.LIME_SHADE, (px, -depth-.03, pz), (px, -depth-.044, pz), .012, "satin", 6)


# ---------------------------------------------------------------- shop fronts

def lamp_globe(b, at, radius=.095, stem=.5, halo=True):
    """A hanging opal globe with a brass collar."""
    x, y, z = at
    b.rod(P.INK, (x, y, z), (x, y, z+stem), .01, "iron", 5)
    b.orb(P.LAMPLIGHT, at, radius, "lit", 8, 4)
    b.can(P.BRASS_PALE, (x, y, z+radius*.82), radius*.42, .055, "brass", 6)
    if halo:
        b.glow(P.EMBER, (x, y-radius*1.4, z), radius*6.2)
        b.glow(P.LAMPLIGHT, (x, y-radius*1.5, z), radius*3.4)


def bottle(b, x, y, z, height, colour, radius=.033):
    b.can(colour, (x, y, z), radius, height, "satin", 7, top=radius*.75)
    b.can(P.BRASS_PALE, (x, y, z+height), radius*.45, height*.34, "brass", 6)


def shelves(b, width, y, levels, rng, spacing=.135, board=True):
    """Boards of bottles at the heights in `levels`, standing at depth `y`."""
    count = max(2, int(width/spacing))
    for z in levels:
        if board:
            b.box(P.TIMBER, (0, y+.02, z-.018), (width, .15, .036), "satin")
        for k in range(count):
            x = -width/2+width*(k+.5)/count+rng.uniform(-.012, .012)
            bottle(b, x, y, z, float(rng.uniform(.11, .25)), pick(rng, BOTTLES), float(rng.uniform(.028, .042)))


def cup(b, at):
    x, y, z = at
    b.can(P.LIME_PALE, (x, y, z), .044, .09, "satin", 12, top=.05)
    b.can(P.TIMBER_DARK, (x, y, z+.089), .038, .003, "matte", 12)
    b.hoop(P.LIMESTONE, (x+.054, y, z+.047), .024, .006, (0, -1, 0), "satin", 10, 4)


def menu_board(b, x, y, z=1.08, width=.38, height=.54):
    b.box(P.INK, (x, y, z), (width, .05, height), "matte")
    b.box("#EBD3A0", (x, y-.028, z), (width-.06, .012, height-.06), "matte")
    b.box(P.GLASS_SKY, (x, y-.04, z+height*.11), (width-.13, .012, height*.46), "satin")
    b.orb(P.EMBER, (x+.02, y-.05, z+height*.2), (.042, .012, .042), "lit", 10, 5)
    for k in range(3):
        b.box(P.TIMBER_DARK, (x, y-.038, z-height*.11-k*.06), (width*.56, .008, .012), "matte")


def door_leaf(b, x, width, height=1.98):
    """A panelled door with a tall light and a brass pull."""
    b.box(P.TIMBER_DARK, (x, .03, height/2+.05), (width, .12, height), "satin")
    b.box("#85573F", (x, -.042, height*.57), (width-.09, .022, height*.64), "pane")
    for s in (-1, 1):
        b.box(P.TIMBER, (x+s*width*.19, -.062, height*.62), (.028, .034, height*.66), "satin")
    b.box(P.TIMBER, (x, -.046, .25), (width-.12, .034, .34), "satin")
    b.box(P.BRASS_PALE, (x+width*.06, -.092, height*.54), (.022, .034, .3), "brass")


def shopfront(b, width, rng, bays=None, height=2.45, lamps=True, glazed=False):
    """A timber shop front, sill at z=0 and frame at y=0.

    `bays` is one letter per bay, left to right: "D" door, "W" lit window,
    "S" stocked shelves behind glass, "O" open to the counter behind.
    """
    if bays is None:
        n = max(3, round(width/.66))
        bays = "".join("D" if i == n//2 else "W" for i in range(n))
    n = len(bays)
    w = width/n
    deep = 1.3 if "O" in bays else .3
    b.box(P.TIMBER_DARK, (0, deep, height/2), (width, .26, height), "matte")
    for i, kind in enumerate(bays):
        x = -width/2+w*(i+.5)
        if kind == "D":
            door_leaf(b, x, w-.03)
        if kind in "WS":
            b.box(pick(rng, P.GLASS_WARM), (x, .17, height/2), (w-.03, .02, height-.3), "pane")
        if kind == "S":
            shelves(b, w-.08, .0, (.36, .76, 1.16, 1.56), rng)
            for z in (.9, 1.3, 1.72):
                b.box(pick(rng, ("#94593A", "#CC8A4A", "#C27B42")), (x, .14, z), (w-.09, .015, .3), "lit")
            b.box(P.TIMBER_WARM, (x, -.06, .2), (w-.06, .06, .4), "satin")
        elif kind == "W":
            for z, tone in ((.6, "#F3B55F"), (1.45, "#B86B3B")):
                b.box(tone, (x, .14, z), (w-.15, .024, .6), "lit")
                if rng.random() < .65:
                    b.box(P.TIMBER_DARK, (x, .11, z-.24), (w-.15, .02, .045), "satin")
                    for k in range(3):
                        high = .1+.09*rng.random()
                        b.box(("#41364A", "#7A4C38", "#32505C")[k], (x+(k-1)*w*.23, .108, z-.22+high/2),
                              (w*.14, .014, high), "matte")
        elif kind == "O":
            b.box(P.TIMBER, (x, .09, .34), (w-.02, .045, .68), "satin")
            b.box("#7C523E", (x, .058, .37), (w-.14, .026, .46), "satin")
            b.box(P.TIMBER_WARM, (x, -.02, .69), (w-.01, .1, .034), "satin")
        if glazed and kind != "D":
            lo, hi, e = .13, height-.19, w/2-.026
            b.quad("#4C7090", (x-e, -.15, lo), (x+e, -.15, lo), (x+e, -.15, hi), (x-e, -.15, hi), "glazing")
        if lamps and i % 2 == 0 and kind != "D":
            z = 1.18 if "O" in bays else 1.72
            y = -.3 if "O" in bays else -.13
            lamp_globe(b, (x, y, z), stem=height-.55-z, halo="O" in bays)
    for i in range(n+1):
        x = -width/2+w*i
        b.box(P.TIMBER_DARK, (x, -.088, height/2-.05), (.056, .086, height-.1), "satin")
        b.box("#835842", (x+.02, -.135, height/2-.05), (.012, .014, height-.14), "satin")
    for z in (.06, .48, height*.66, height*.81, height-.16):
        b.box(P.TIMBER_DARK, (0, -.09, z), (width, .1, .044), "satin")
    b.box(P.INK, (0, -.066, height-.07), (width+.12, .185, .18), "satin")


def counter(b, width, rng, depth=1.0, top=.86):
    """A bar with a lit bottle wall behind, `depth` metres back from the shop front."""
    b.box("#8E5C44", (0, depth+.14, 1.13), (width, .09, 2.24), "satin")
    b.box("#4E3139", (0, .36, top/2-.02), (width, .28, top-.04), "satin")
    panels = max(1, round(width/.66))
    for i in range(panels):
        x = -width/2+width*(i+.5)/panels
        b.box("#623A39", (x, .212, top/2-.03), (width/panels-.1, .012, top-.28), "satin")
        b.box("#7E4F3B", (x, .202, top/2-.03), (width/panels-.2, .008, top-.4), "satin")
    b.box("#84532F", (0, .36, top-.045), (width, .4, .07), "satin")
    b.box("#D2A066", (0, .35, top+.008), (width+.05, .42, .034), "satin")
    cases = max(2, round(width/.62))
    cw = width/cases
    for i in range(cases):
        x = -width/2+cw*(i+.5)
        b.box(P.TIMBER, (x, depth+.07, 1.36), (cw-.012, .07, 1.16), "matte")
        b.box("#F2AC52" if i % 3 == 0 else "#C56E33", (x, depth+.028, 1.36), (cw-.07, .014, 1.08), "lit")
        with b.at(x, 0, 0):
            shelves(b, cw-.05, depth-.06, (1.1, 1.48, 1.86), rng, spacing=.14)
        if i % 2 == 0:
            b.orb(P.LAMPLIGHT, (x, depth-.3, 1.84), (.12, .11, .098), "lit", 12, 5, half=True)
            b.glow("#FFAC5A", (x, depth-.42, 1.8), .88)
    # Crockery, a stack of saucers, oranges and the pot.
    z = top+.026
    for u in (-.17, -.045, .03, .1):
        cup(b, (u*width, .29+.02*rng.random(), z))
    for k in range(5):
        b.can(P.LIME_PALE, (width*.14, .27, z+k*.017), .085, .013, "satin", 12)
    for row, count in ((0, 3), (1, 2)):
        for k in range(count):
            b.orb("#EF9C3A" if (row+k) % 2 else "#D97A36", (-width*.28+.075*k+.037*row, .27, z+.042+.062*row),
                  .042, "matte", 9, 6)
    with b.at(-width*.08, .27, z):
        b.orb("#BD743B", (0, 0, .11), (.115, .095, .1), "brass", 14, 9)
        b.can("#E3AE62", (0, 0, .196), .08, .028, "brass", 12)
        b.can(P.TIMBER_DARK, (0, 0, .224), .026, .045, "satin", 8)
        b.hoop(P.TIMBER_DARK, (.102, 0, .118), .07, .012, (0, -1, 0), "iron", 14, 5)
        b.sweep("#CC9555", [(-.075, 0, .1), (-.14, 0, .13), (-.185, 0, .205)], (.028, .018, .012), "brass", 7)


# ---------------------------------------------------------------- upper storeys

def window_storey(b, width, stone, rng, height=2.9, fine=True, balcony=1.1, ground=False):
    """One storey: piers, two tall windows and, above the ground floor, a railed balcony."""
    body = height-.14
    if ground:
        b.box(stone, (0, .31, .07), (width-.02, .38, .14), "stone")
    else:
        b.box(P.LIME_PALE, (0, -balcony/2, .07), (width, balcony+.04, .14), "stone")
        b.box(P.LIME_SHADE, (0, -balcony-.022, .048), (width-.02, .024, .07), "stone")
    b.box(stone, (0, .31, .14+body/2), (width-.02, .38, body), "stone")
    for x in (-width/2+.13, 0, width/2-.13):
        b.box(stone, (x, .05, .14+body/2), (.25, .14, body), "stone")
        if fine:
            b.box(P.LIME_SHADE, (x, -.028, .27), (.29, .03, .13), "stone")
    b.box(P.LIME_PALE, (0, .02, height-.04), (width+.02, .23, .15), "stone")
    span, tall = width/2-.43, height*.78
    for s in (-1, 1):
        x = s*width/4
        mid = .17+tall/2
        b.box(P.INK, (x, .086, mid), (span+.09, .03, tall+.09), "satin")
        b.box("#C48D5C" if rng.random() < .3 else P.GLASS_SKY, (x, .062, mid), (span, .014, tall), "pane")
        for k in (1, 2):
            b.box(P.TIMBER_DARK, (x-span/2+span*k/3, .05, mid), (.03, .014, tall), "satin")
        b.box(P.TIMBER_DARK, (x, .049, .17+tall*.77), (span, .014, .032), "satin")
        b.box(P.LIME_PALE, (x, .0, .165), (span+.17, .17, .05), "stone")
        if fine:
            b.box(P.BRASS_PALE, (x+span*.1, .04, mid-.14), (.022, .014, .2), "brass")
    if not ground:
        rail(b, width-.1, .92, bay=1.0, gap=.17 if fine else .28, fine=False, at=(0, -balcony+.05, .14))
