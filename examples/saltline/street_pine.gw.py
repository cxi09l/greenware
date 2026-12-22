"""The old pine leaning out of the corner planter, its crown spread over the pavement.

The origin is the foot of the trunk in the planter soil. The bough reaches
toward +X. Change `height` and `reach` to reshape the whole tree.
"""
import numpy as np

from flora import SUNLIT, crown, limb, needle_pad, tuft
from greenware import declare
from kit import Build, bezier

PARAMS = {"height": declare.number(2.7, 1.8, 4.5, unit="m"), "reach": declare.number(4.2, 2., 6., unit="m"),
          "spread": declare.number(1., .6, 1.5), "seed": 5}

# The main bough as shares of (reach, height), with its sideways drift in metres.
BOUGH = ((0, 0, 0), (.04, .33, -.02), (.21, .56, -.42), (.31, .73, -.44), (.46, .88, -.46), (.63, .96, -.5),
         (.81, .94, -.43), (1., .99, -.36))


def build(p):
    b = Build("street_pine")
    rng = np.random.default_rng(p.seed)
    reach, high, wide = p.reach, p.height, p.spread
    bough = np.array([(x*reach, y, z*high) for x, z, y in BOUGH])
    bough[0, 2] = -.12

    def along(t):
        return bezier(bough, np.atleast_1d(t))[0]

    limb(b, bough, .225, .05, rng, sides=17, step=.11, cork=True)
    # Two rising limbs carry the crown's upper tier.
    for start, ends, r in ((.44, ((-.16, .18, .34), (-.32, .06, .72), (-.34, .1, 1.1)), .12),
                           (.58, ((.34, -.1, .5), (.74, .34, .68), (1.36, .42, .62)), .088)):
        root = along(start)
        limb(b, [root]+[root+np.array(e) for e in ends], r, .026, rng, sides=9, step=.1, cork=True)
    for k in range(7):
        a = k*.9+rng.uniform(-.2, .2)
        out = np.array((np.cos(a), np.sin(a), 0))
        b.sweep("#6C4331", [out*.08+(0, 0, .2), out*.22+(0, 0, .02), out*.36*rng.uniform(.8, 1.1)-(0, 0, .12)],
                (.075, .048, .016), "bark", 6)

    # Needle clouds: a row riding the far half of the bough, and a tier above it.
    pads = []
    for i in range(8):
        t = .5+.5*(i+.5)/8
        at = along(t)+((i % 2)*.12, (-.24 if i % 2 else .2)*wide+rng.uniform(-.1, .1),
                       rng.uniform(.0, .2)-(.14 if i % 3 == 2 else 0))
        pads.append((at, rng.uniform(.4, .5)*wide, along(t-.04)))
    for i, t in enumerate((.66, .75, .87, .95, 1.0)):
        at = along(t)+(rng.uniform(-.1, .25), rng.uniform(-.1, .3)*wide, rng.uniform(-.34, -.16))
        pads.append((at, rng.uniform(.27, .33)*wide, along(t-.03)))
    root = along(.44)
    for offset, size in (((-.33, .08, 1.16), .5), ((-.6, .3, .92), .36)):
        pads.append((root+offset, size*wide, root+(-.3, .07, .76)))
    root = along(.58)
    for offset, size in (((.8, .36, .74), .46), ((1.38, .42, .66), .4)):
        pads.append((root+offset, size*wide, root+(.6, .2, .66)))
    for at, size, feed in pads:
        if np.linalg.norm(at-feed) > .22:
            limb(b, [feed, (feed+at)/2+(.01, -.02, .03), at], .022, .008, rng, sides=5, step=.14)
        # A shaded heart of painted sprays, and single needles over it for the outline.
        needle_pad(b, at, size*.72, rng, count=17 if size > .38 else 12, depth=.66, card=(.56, .86))
        crown(b, at, size, rng, depth=.68, height=.36, density=190, length=.125)
    # Loose tufts hanging along the near, lower edge of the crown.
    for t in np.linspace(.6, 1., 34):
        at = along(t)+(rng.uniform(-.2, .28), rng.uniform(-.55, -.1)*wide, rng.uniform(-.32, -.04))
        b.sweep("#56383A", [along(t)-(0, 0, .02), (along(t)+at)/2+(0, 0, .03), at], (.012, .007, .003), "bark", 3,
                caps=False)
        tuft(b, at, (rng.uniform(-.3, .5), -.5, rng.uniform(.0, .7)), rng.uniform(.12, .17), rng, needles=26,
             tones=SUNLIT)
    return b.asset()
