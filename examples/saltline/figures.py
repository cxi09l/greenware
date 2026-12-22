"""Simple townspeople, drawn from one set of proportions.

Everything is measured in head heights (`u`, a seventh and a half of the
height), so a taller or shorter person keeps their build.
"""
import numpy as np

import palette as P
from kit import mixed

# pose name: elbow and wrist offsets from the shoulder, in head heights (x outward, y back, z up).
POSES = {
    "swing_back": ((.14, .34, -1.22), (.2, .46, -2.36)),
    "swing_front": ((.16, -.22, -1.24), (.18, -.66, -2.28)),
    "rest": ((.18, .06, -1.28), (.2, -.08, -2.44)),
    "hold": ((.24, .02, -1.2), (-.34, -.66, -.98)),
    "strap": ((.22, -.1, -1.14), (-.42, -.5, -.3)),
    "serve": ((.3, -.42, -1.02), (-.3, -1.5, -1.42)),
}


def ring(z, wide, deep, y=0., sides=10):
    t = np.arange(sides)*2*np.pi/sides
    return np.stack([wide*np.cos(t), y+deep*np.sin(t), np.full(sides, z)], axis=-1)


def person(b, height, shirt, trousers, skin, hair, shoes=P.TIMBER_DARK, stride=0., arms=("rest", "rest"),
           style="short", turn=0., skirt=False):
    """Stand a person at the origin facing -Y. Returns (u, hand positions)."""
    u = height/7.5
    profile = ((3.72, .66, .44), (3.98, .72, .46), (4.38, .6, .39), (4.96, .7, .45), (5.66, .9, .53),
               (6.06, .93, .46), (6.26, .68, .36), (6.4, .26, .25))
    lattice = np.stack([ring(z*u, w*u, d*u) for z, w, d in profile])
    tone = np.array([trousers if z < 3.9 else shirt for z, _, _ in profile])
    from kit import lin

    colours = np.array([[lin(c)]*lattice.shape[1] for c in tone])
    b.grid(colours, lattice[:, ::-1], "matte", cyclic=True)
    b.polys(trousers, [lattice[0][::-1]], "matte")
    if skirt:
        b.can(trousers, (0, 0, 2.7*u), .9*u, 1.3*u, "matte", 10, top=.64*u)
    for s, step in ((-1, -stride), (1, stride)):
        hip = (s*.36*u, 0, 3.86*u)
        foot_y = step*u*1.1
        knee = (s*.39*u, foot_y*.42-.16*u, 2.08*u)
        ankle = (s*.43*u, foot_y, .42*u)
        b.rod(trousers, hip, knee, .39*u, "matte", 7, end=.27*u, caps=False)
        b.orb(trousers, knee, .275*u, "matte", 6, 4)
        b.rod(trousers, knee, ankle, .26*u, "matte", 7, end=.18*u, caps=False)
        b.orb(shoes, (ankle[0], foot_y-.2*u, .24*u), (.25*u, .54*u, .2*u), "satin", 8, 5)
        b.box(mixed(shoes, "#FFF4E4", .7), (ankle[0], foot_y-.2*u, .06*u), (.42*u, .9*u, .1*u), "matte")
    hands = []
    for s, pose in zip((-1, 1), arms):
        shoulder = np.array((s*.92*u, 0, 5.86*u))
        elbow_at, wrist_at = POSES[pose]
        elbow = shoulder+np.array((s*elbow_at[0], elbow_at[1], elbow_at[2]))*u
        wrist = shoulder+np.array((s*wrist_at[0], wrist_at[1], wrist_at[2]))*u
        b.orb(shirt, shoulder, .29*u, "matte", 7, 5)
        b.rod(shirt, shoulder, elbow, .27*u, "matte", 7, end=.19*u, caps=False)
        b.orb(shirt, elbow, .195*u, "matte", 6, 4)
        b.rod(skin if style in ("short", "bun") else shirt, elbow, wrist, .175*u, "matte", 7, end=.115*u, caps=False)
        hand = wrist+(wrist-elbow)/np.linalg.norm(wrist-elbow)*.17*u
        b.orb(skin, hand, (.15*u, .13*u, .23*u), "matte", 6, 4)
        hands.append(hand)
    b.can(skin, (0, -.04*u, 6.3*u), .21*u, .5*u, "matte", 7)
    with b.at(0, -.08*u, 6.96*u, turn=turn):
        head(b, u, skin, hair, style)
    return u, hands


def head(b, u, skin, hair, style):
    b.orb(skin, (0, 0, 0), (.4*u, .43*u, .53*u), "matte", 10, 8)
    b.orb(hair, (0, .06*u, .13*u), (.455*u, .49*u, .43*u), "satin", 10, 5, half=True)
    b.orb(hair, (0, .23*u, .04*u), (.41*u, .29*u, .46*u), "satin", 8, 5)
    b.orb(skin, (0, -.42*u, -.07*u), (.07*u, .085*u, .1*u), "matte", 5, 3)
    b.sweep("#7A3E38", [(-.11*u, -.385*u, -.25*u), (0, -.41*u, -.27*u), (.11*u, -.385*u, -.245*u)], .018*u,
            "matte", 4)
    for s in (-1, 1):
        b.orb(hair, (s*.165*u, -.395*u, .03*u), (.055*u, .03*u, .036*u), "matte", 5, 3)
        b.sweep(hair, [(s*.075*u, -.415*u, .12*u), (s*.18*u, -.405*u, .15*u), (s*.29*u, -.35*u, .12*u)],
                .022*u, "matte", 4)
        b.orb(skin, (s*.41*u, .02*u, -.06*u), (.055*u, .1*u, .13*u), "matte", 5, 3)
    if style == "long":
        b.orb(hair, (0, .28*u, -.36*u), (.43*u, .23*u, .68*u), "satin", 8, 6)
    elif style == "bun":
        b.orb(hair, (0, .34*u, .46*u), .23*u, "satin", 7, 5)
    elif style == "hat":
        b.can("#D8BA8A", (0, .02*u, .25*u), .72*u, .07*u, "matte", 12)
        b.orb("#E6CFA8", (0, .02*u, .3*u), (.47*u, .5*u, .36*u), "matte", 10, 4, half=True)
        b.can("#76483A", (0, .02*u, .32*u), .48*u, .09*u, "satin", 12)
