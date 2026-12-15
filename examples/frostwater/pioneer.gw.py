"""A light-seeking pioneer with a clear bole and a ragged crown of broad leaves."""
from math import atan2, degrees, hypot

import numpy as np
from greenware import Asset, ribbon, stem, streams

PARAMS = {"seed": 1901}

# Fork height, compass angle from +X, horizontal reach, rise, leaf scale.
# The two longest pairs grow across different axes and at different heights.
ARMS = (
    (2.70,  19, 1.19, .80, .99),
    (2.96, 153, 1.24, .93, 1.00),
    (3.15, 272, 1.32, .99, 1.03),
    (3.47,  88, 1.33, 1.02, 1.02),
    (3.78, 181, 1.33, 1.09, 1.04),
    (4.04,   4, 1.34, 1.14, 1.00),
    (4.48, 222, 1.24, 1.05, .98),
    (4.84,  53, 1.16, 1.08, .97),
    (5.26, 310, 1.04, .97, .94),
    (5.67, 131,  .86, .92, .89),
    (6.08, 248,  .62, .80, .82),
)

# A slim stalk opens into a round shoulder. The two pointed ends keep the
# far blade down to two triangles, with the widest point just past centre.
# The three stations removed at the first switch lie on straight stretches
# of the width profile. A full shoulder holds area when the stalk fills out.
BLADE = (0, .0275, .055, .4575, .86, 1, .855, .71, 0)


def leaf_paint():
    """One opaque blade. The cream midrib forks into fine ascending veins."""
    v, u = np.mgrid[0:1:256j, -1:1:128j]
    x = np.abs(u)
    rib = np.exp(-((x / (.018 + .025 * (1 - v))) ** 2))
    branch = (v - .12*x - .085*x*x + .01*u) * 7
    veins = np.exp(-90 * (branch - np.round(branch))**2) * (1 - x)
    light = .76 + .19*v - .09*x + .13*veins + .26*rib
    rgb = light[..., None] * [133, 164, 74] + rib[..., None] * [42, 22, 8]
    return np.rint(rgb).clip(0, 255).astype(np.uint8)


def spray(tree, parent, rng, scale, count, start, tip_pitch=None):
    """Stagger leaves up a shoot. The oldest leaves tuck into the crown."""
    phase = rng.uniform(0, 360)
    for k in range(count):
        t = k / (count - 1)
        yaw = phase + 137.5*k + rng.uniform(-11, 11)
        turn = (rng.uniform(49, 83), rng.uniform(-21, 21), yaw)
        size = scale * (.99 - .18*t) * rng.uniform(.91, 1.09)
        if k == count-1 and tip_pitch is not None:
            # Carry one long blade straight out beyond the upturned arm.
            turn, size = (93 - tip_pitch, 4, 0), scale
        blade = ribbon(.408*size, .224*size, profile=BLADE, bend=rng.uniform(11, 26))
        tree.part(blade, on=parent, along=start+(1-start)*t,
                  group="outline", turn=turn,
                  material="flush" if k >= count-2 else "leaf",
                  values={"dry": rng.uniform(.018, .15) * (1 - .6*t)})


def build(p):
    tree = Asset("pioneer")
    pick = streams(p.seed)
    paint = leaf_paint()
    tree.material("bark", base_color="#816859", roughness=.94)
    tree.material("leaf", base_color="#C6DFDC", base_map=paint, double_sided=True, roughness=.77)
    tree.material("flush", base_color="#FFF9CA", base_map=paint, double_sided=True, roughness=.71)
    bole = tree.part(stem(7.08, (.065, .005), sides="round", bend=1.6),
                     group="bole", material="bark")
    for i, (z, azimuth, reach, rise, scale) in enumerate(ARMS):
        pitch = degrees(atan2(reach, rise))
        span = hypot(reach, rise)
        limb = tree.part(stem(span, (.026-.0015*i, .003), sides=5, bend=-9),
                         group="limbs", material="bark", on=bole, along=z/7.08,
                         turn=(pitch+4.5, 0, azimuth+90))
        forks = pick(f"forks_{i}")
        for j, along in enumerate((.34, .54, .72) if i < 7 else (.39, .66)):
            side = 1 if (i+j) % 2 else -1
            length = span * (.37-.058*j) * forks.uniform(.93, 1.06)
            twig = tree.part(stem(length, (.008, .0018), sides=3, bend=-8),
                             group="twigs", material="bark", on=limb, along=along,
                             turn=(forks.uniform(42, 57), 0, side*forks.uniform(79, 110)))
            spray(tree, twig, pick(f"side_{i}_{j}"), scale, 9, .30)
            # Small basal leaves at the shaded forks can thin independently.
            # Each pair still grows from the same twig as the adult leaves.
            buds = pick(f"buds_{i}_{j}")
            for k in range(2):
                bud = ribbon(.145*scale, .078*scale, profile=BLADE, bend=15)
                tree.part(bud, on=twig, along=.11+.11*k, group="inner", material="leaf",
                          turn=(buds.uniform(39, 66), 10*side, 163*k+buds.uniform(-22, 22)))
        spray(tree, limb, pick(f"arm_{i}"), scale, 12, .33, pitch-4.5)

    # The last, unfurling leaves grow directly from the flexible leader.
    spray(tree, bole, pick("leader"), .78, 11, .922)
    tree.part(ribbon(.325, .118, profile=(0, 1, 0), bend=12),
              on=bole, along=1, turn=(9, 0, 70), group="outline", material="flush")
    tree.behaviour("wind", reference_height=7.4)
    tree.levels(4, outline="keep", inner="thin")
    tree.targets(triangles={0: 10_000, 3: 1450}, cover_by_band={1: .10, 2: .30, 3: .45})
    return tree
