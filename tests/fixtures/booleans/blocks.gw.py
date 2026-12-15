"""Four solids made by joining, intersecting and cutting: a pair of overlapping blocks, a round core taken
from a block, a free-form octahedron's top with painted corners and a value that runs up it, and an
octahedron with one tip cut away. Each has its own material, so every engine's volume can be read back."""
import numpy as np

from greenware import Asset, box, cut, cylinder, intersect, join, mesh

PARAMS = {}
# An octahedron of half-diagonal 0.1 about its centre: |x| + |y| + |z| <= 0.1.
P = np.array([[.1, 0, 0], [-.1, 0, 0], [0, .1, 0], [0, -.1, 0], [0, 0, .1], [0, 0, -.1]])
F = np.array([[0, 2, 4], [2, 1, 4], [1, 3, 4], [3, 0, 4], [2, 0, 5], [1, 2, 5], [3, 1, 5], [0, 3, 5]], np.uint32)


def build(p):
    a = Asset("blocks")
    pair = join(box(.3, .2, .1), box(.2, .3, .1, at=(.04, .06, .05)), at=(0, 0, .05))
    a.part(pair, group="pair", material="wood")
    core = intersect(box(.3, .2, .15), cylinder(.04, .4, axis="+y", sides=24, at=(.05, -.2, .01)), at=(.6, 0, .075))
    a.part(core, group="core", material="metal")
    painted = mesh(P, F, crease_deg=30, values={"wear": 0.5 + 2 * P[:, 2]},
                   colors=np.column_stack([.5 + 2 * P, np.ones(6)]))
    a.part(intersect(painted, box(.3, .3, .2, at=(0, 0, .13)), at=(-.6, 0, -.03)), group="gem", material="stone")
    worn = mesh(P, F, crease_deg=30, values={"wear": np.full(6, .625)})
    a.part(cut(worn, box(.05, .1, .1, at=(.08, 0, 0)), at=(0, .6, .1)), group="worn", material="plaster")
    return a
