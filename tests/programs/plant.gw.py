"""M0-13's asset: a potted plant. A tube for the pot, a bent three-sided stem for the trunk, four
branches placed along it, and leaves along each branch, all sharing one wind beat."""
from greenware import Asset, ribbon, stem, tube

PARAMS = {"height": 0.8, "branches": 4, "leaves": 3}


def build(p):
    asset = Asset("plant")
    pot = asset.part(tube(0.15, (0.08, 0.10)), group="pot", material="stone")
    trunk = asset.part(stem(p.height, (0.02, 0.006), bend=15), group="culm", material="bark", on=pot,
                       at=(0, 0, 0.15))
    for i in range(p.branches):
        branch = asset.part(stem(0.3, (0.008, 0.002), bend=30), group="culm", material="bark", on=trunk,
                            along=0.35 + 0.15 * i, turn=(55, 0, 90 * i + 20))
        for j in range(p.leaves):
            asset.part(ribbon(0.12, 0.05, bend=20), group="leaf", material="leaf", on=branch,
                       along=0.3 + 0.3 * j, turn=(50, 0, 120 * j))
    return asset
