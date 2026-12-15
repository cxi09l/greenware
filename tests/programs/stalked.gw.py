"""M1-13's asset: a shrub whose every leaf sits on its own stalk. The leaves are thinned and the stalks folded into
them, so a stalk goes with its leaf; a cover target has the build calibrate the thinned levels by measuring."""
from greenware import Asset, fold, ribbon, stem, streams

PARAMS = {"seed": 11, "branches": 7, "leaves": 14, "cover": 0.15}


def build(p):
    shrub = Asset("stalked")
    pick = streams(p.seed)
    shape, place = pick("shape"), pick("place")
    trunk = shrub.part(stem(1.4, (0.03, 0.008), bend=6), group="culm", material="bark")
    for i in range(p.branches):
        t = i / max(1, p.branches - 1)
        limb = shrub.part(stem(0.9 - 0.4 * t, (0.012, 0.003), bend=-20), group="culm", material="bark", on=trunk,
                          along=0.3 + 0.65 * t, turn=(58 - 18 * t, 0, 137.5 * i + place.uniform(-10, 10)))
        for k in range(p.leaves):
            u = k / (p.leaves - 1)
            stalk = shrub.part(stem(0.05, (0.002, 0.0012), bend=10), group="stalk", material="bark", on=limb,
                               along=0.2 + 0.78 * u, turn=(place.uniform(40, 70), 0, 137.5 * k))
            shrub.part(ribbon(0.13 * shape.uniform(0.85, 1.1), 0.06, bend=shape.uniform(10, 25)), group="leaf",
                       material="leaf", on=stalk, along=1.0, turn=(shape.uniform(10, 30), 0, 0))
    shrub.levels(4, leaf="thin", stalk=fold("leaf"))
    shrub.targets(cover_by_band=p.cover)
    return shrub
