"""A tall pine on the far kerb that leans back over the road.

The origin is the middle of its planter at street level. The trunk rises and
arches toward -X, spreading toward +Y.
"""
import numpy as np

from flora import crown, limb, needle_pad
from greenware import declare
from kit import Build, bezier

PARAMS = {"height": declare.number(4.6, 3., 6.5, unit="m"), "reach": declare.number(8., 4., 10., unit="m"),
          "seed": 17}
# The trunk as shares of (reach, height), with its drift toward +Y in metres.
TRUNK = ((0, -.06, 0), (.045, .53, .1), (.17, .8, .08), (.37, .93, 0), (.56, .975, .9), (.7, .98, 1.18),
         (.88, 1.0, 1.54), (1., 1.03, 1.55))


def build(p):
    b = Build("kerb_pine")
    rng = np.random.default_rng(p.seed)
    trunk = np.array([(-x*p.reach, y, z*p.height) for x, z, y in TRUNK])
    trunk[0, 2] = -.3

    def along(t):
        return bezier(trunk, np.atleast_1d(t))[0]

    limb(b, trunk, .31, .15, rng, sides=11, step=.25, cork=True, plate=.17)
    for i in range(10):
        t = .4+.6*i/9
        side = (1.1 if i % 3 == 2 else -.45 if i % 3 == 0 else .2)*rng.uniform(.7, 1.2)
        at = along(t)+(rng.uniform(-.35, .35), side, rng.uniform(.04, .32))
        feed = along(t-.05)
        if np.linalg.norm(at-feed) > .45:
            limb(b, [feed, (feed+at)/2+(0, 0, .14), at], .068, .02, rng, sides=6, step=.25)
        size = rng.uniform(.8, .95)
        needle_pad(b, at, size*.84, rng, count=36, depth=.72, card=(.52, .84))
        crown(b, at, size, rng, depth=.72, height=.34, density=52, length=.17, needles=14)
    stone = "#E0C5B0"
    b.box("#624F3C", (0, 0, .022), (1.3, 1.3, .064), "bark")
    for s in (-1, 1):
        b.box(stone, (.68*s, 0, .05), (.075, 1.43, .13), "stone")
        b.box(stone, (0, .68*s, .05), (1.28, .075, .13), "stone")
    return b.asset()
