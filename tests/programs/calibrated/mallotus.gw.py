"""A young Mallotus with a clear bole and clusters of long-stalked leaves on upcurving shoots."""
from greenware import Asset, ribbon, stem, streams

PARAMS = {"seed": 1901, "height": 7.0, "branches": 9}

# The narrow first two intervals form the leaf stalk. The blade broadens near its base and tapers to a point.
LEAF_PROFILE = (0.025, 0.025, 0.035, 0.72, 1.0, 0.83, 0.48, 0.0)


def crown_leaves(asset, shoot, count, leaf_rng, scale=1.0):
    offset = leaf_rng.uniform(0, 360)
    for k in range(count):
        t = k / (count - 1)
        size = scale * (1 - 0.30 * t) * leaf_rng.uniform(0.93, 1.08)
        blade = ribbon(0.42 * size, 0.225 * size, profile=LEAF_PROFILE, bend=leaf_rng.uniform(8, 26))
        asset.part(blade, group="leaf", material="leaf", on=shoot, along=0.40 + 0.57 * t,
                   turn=(leaf_rng.uniform(50, 84), leaf_rng.uniform(-24, 24), offset + 137.5 * k),
                   values={"dry": leaf_rng.uniform(0.008, 0.197)})


def build(p):
    tree = Asset("mallotus")
    pick = streams(p.seed)
    branching, leaves = pick("branch"), pick("leaf")
    trunk = tree.part(stem(p.height, (0.065, 0.005), sides="round", bend=2.5), group="culm", material="bark")
    for i in range(p.branches):
        t = i / max(1, p.branches - 1)
        length = (2.04 - 0.93 * t) * branching.uniform(0.93, 1.07)
        limb = tree.part(stem(length, (0.025 - 0.009 * t, 0.003), sides=7, bend=-25),
                         group="culm", material="bark", on=trunk, along=0.38 + 0.51 * t,
                         turn=(64 - 10 * t, 0, 137.5 * i + branching.uniform(-8, 8)))
        for j, along in enumerate((0.43, 0.62, 0.79)):
            azimuth = (85 if j % 2 == 0 else -85) + branching.uniform(-15, 15)
            shoot = tree.part(stem(length * (0.33 - 0.05 * j), (0.008, 0.002), sides=5, bend=-14),
                              group="culm", material="bark", on=limb, along=along,
                              turn=(branching.uniform(35, 52), 0, azimuth))
            crown_leaves(tree, shoot, 8, leaves)
        crown_leaves(tree, limb, 10, leaves)
    leader = tree.part(stem(0.35, (0.005, 0.001), bend=-10), group="culm", material="bark",
                       on=trunk, along=1.0, turn=(12, 0, 45))
    crown_leaves(tree, leader, 10, leaves, 0.82)
    tree.levels(culm="keep", leaf="thin")
    tree.behaviour("wind", reference_height=p.height)
    tree.targets(triangles={0: 10_000}, cover_by_band={1: 0.10, 2: 0.30, 3: 0.45})  # by level: a proposal
    return tree
