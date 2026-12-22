"""An umbrella pine in a stone bed, for the pavement.

The origin is the top of the bed. The bed's footing reaches down far enough to
stay buried where the pavement falls away. `height` scales trunk and crown;
`crown` widens the crown alone.
"""
import numpy as np

from flora import GOLDEN, crown, limb, needle_pad
from greenware import declare
from kit import Build, bezier

PARAMS = {"height": declare.number(4., 1.2, 7., unit="m"), "crown": declare.number(1., .6, 1.6),
          "full": declare.toggle(True), "seed": 3}


def build(p):
    b = Build("pine")
    rng = np.random.default_rng(p.seed)
    s = p.height/6.3
    deep = .31*s+.12
    stone = "#E6C8B2"
    b.span("#C3A491", (-.77*s, -.77*s, -deep), (.77*s, .77*s, 0), "stone")
    b.box("#64503B", (0, 0, .016*s), (1.42*s, 1.42*s, .05*s), "bark")
    for side in (-1, 1):
        b.box(stone, (.75*s*side, 0, .032*s), (.085*s, 1.58*s, .12*s), "stone")
        b.box(stone, (0, .75*s*side, .032*s), (1.41*s, .085*s, .12*s), "stone")
    spine = np.array([(0, 0, 0), (.08, .02, 1.1), (-.2, .12, 2.35), (-.06, 0, 3.45), (.32, .18, 4.55),
                      (.42, .02, 5.6)])*s
    limb(b, spine, .33*s, .055*s, rng, sides=11 if p.full else 7, step=.3*s, cork=p.full)
    for k in range(6):
        a = k*1.05+rng.uniform(-.2, .2)
        out = np.array((np.cos(a), np.sin(a), 0))*s
        b.sweep("#6C4331", [(0, 0, .5*s), out*.34+(0, 0, .12*s), out*.62], (.13*s, .08*s, .02*s), "bark", 5)

    def at_height(z):
        return np.array([np.interp(z, spine[:, 2], spine[:, k]) for k in range(3)])

    wide = p.crown*s
    for j in range(16):
        a = j*GOLDEN+.3
        tier = j/15  # 0 is the top of the crown, 1 its skirt
        h = (5.95-2.7*tier)*s
        out = (.5+1.55*min(1., tier*1.6))*wide
        base = at_height(h-(.55+.3*tier)*s)
        tip = base+(np.cos(a)*out, np.sin(a)*out, h-base[2])
        limb(b, [base, (base+tip)/2-(0, 0, .25*s), tip], .066*s, .015*s, rng, sides=6, step=.34*s)
        size = wide*rng.uniform(.98, 1.28)
        needle_pad(b, tip, size*.84, rng, count=13 if p.full else 8, depth=.85)
        if p.full:
            crown(b, tip, size, rng, depth=.85, height=.34, density=44, length=.2*s+.03, needles=11)
    needle_pad(b, spine[-1]+(0, 0, .3*s), .9*wide, rng, count=14 if p.full else 9, depth=.9)
    if p.full:
        crown(b, spine[-1]+(0, 0, .3*s), 1.05*wide, rng, depth=.9, height=.4, density=60, length=.2*s+.03, needles=11)
    return b.asset()
