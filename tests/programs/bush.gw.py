# /// script
# dependencies = ["numpy"]
# ///
"""M0-14's asset: the spec's bush. 400 leaves along one stem, placed from arrays in one call, each a
golden angle (137.5 degrees) around from the last and leaning out, with a dryness from the leaf stream."""
import numpy as np

from greenware import Asset, ribbon, stem, streams

PARAMS = {"seed": 7, "leaves": 400}


def build(p):
    asset = Asset("bush")
    pick = streams(p.seed)
    crown = asset.part(stem(length=1.2, radius=0.015), group="culm", material="bark")
    n = p.leaves
    lean = pick("lean").uniform(40.0, 70.0, n)
    asset.parts(ribbon(length=0.08, width=0.04), group="leaf", material="leaf", on=crown,
                along=np.linspace(0.3, 1.0, n), turn=np.column_stack([lean, np.zeros(n), np.arange(n) * 137.5]),
                values={"dry": pick("leaf").uniform(0.0, 0.2, n)})
    return asset
