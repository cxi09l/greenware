"""A rosette agave with pale-edged blades. The origin is at soil level."""
import numpy as np

import flora
from greenware import declare
from kit import Build

PARAMS = {"size": declare.number(.7, .3, 1.5, unit="m"), "blades": declare.whole(30, 12, 48), "seed": 9}


def build(p):
    b = Build("agave")
    rng = np.random.default_rng(p.seed)
    flora.agave(b, (0, 0, 0), p.size, rng, blades=p.blades)
    for k in range(9):
        a = k*.7
        b.orb("#96877A", (.2*p.size*np.cos(a), .2*p.size*np.sin(a), 0), (.04, .034, .022), "stone", 6, 3)
    return b.asset()
