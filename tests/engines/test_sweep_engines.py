"""M2-05: a sweep's width and depth at each point, rounded ends and creases as each engine holds them, every triangle one
to one, the near level and the far ones, and skinned over a joint."""
import json
from pathlib import Path

import pytest

from engines.common import through
from greenware.bundle.read import read_bundle

PROGRAM = """import numpy as np

from greenware import Asset, bevel, geom, sphere, sweep

BENT = geom.rounded_path([(0, 0, .03), (0, 0, .4), (0, -.32, .27)], .02)
BENT = np.vstack([BENT[:1], [(0, 0, z) for z in (.12, .2, .28)], BENT[1:]])
WAY = np.array([0, -.32, -.13])


def build(p):
    a = Asset("sweep_study")
    if p.skinned:
        thigh = a.bone("thigh", at=(0, 0, .9), toward=(0, 0, -1), length=.4)
        shin = a.bone("shin", on=thigh, toward=WAY, length=.34)
        a.part(sweep(geom.profile_circle(.05, sides=12), BENT, scale=np.column_stack([np.linspace(1, .8, len(BENT))] * 2),
                     crease_deg=45, fold=True, round_ends=.02), group="leg", material="cloth", on=thigh)
        a.part(sphere(.048), group="cap", material="metal", on=shin)
        return a
    a.part(sweep((.1, .08), BENT, fold=True, round_ends=(0, .03)), group="elbow", material="cloth")
    a.part(sweep(geom.profile_circle(.05), [(0, 0, 0), (0, 0, .1), (0, 0, .3)], scale=[(1, .8), (1.2, 1), (.6, .4)], twist=30,
                 crease_deg=60, round_ends=.04), group="forearm", material="skin", at=(.4, 0, .1))
    boxes = [geom.profile_rounded_rect(w, .08, .02) for w in (.1, .16, .1)]
    a.part(bevel(sweep(boxes, [(0, 0, 0), (0, 0, .1), (0, 0, .3)]), .004, edges="top"), group="vase", material="stone",
           at=(.8, 0, 0))
    a.levels(count=3)
    return a


PARAMS = {"skinned": SKINNED}
"""


ENGINES = [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ("unreal", "unity", "godot", "blender", "three")]


def landed(workspace, engine, skinned):
    program = Path("programs/sweep_study.gw.py")
    program.write_text(PROGRAM.replace("SKINNED", str(skinned)), encoding="utf-8")
    return through(engine, str(program), f"M2-05/{'skinned' if skinned else 'sweeps'}")


@pytest.mark.engine
@pytest.mark.parametrize("engine", ENGINES)
def test_swept_limbs_land_alike(workspace, engine):
    report = landed(workspace, engine, False)
    levels = read_bundle(Path("out/sweep_study")).levels
    assert len(levels) == 3 and len(json.loads(Path(report["receipt"]).read_bytes())["levels"]) == 3
    assert report["checks"]["unmatched"] == 0 and report["checks"]["facing"] == 1
    assert report["checks"]["triangles"]["matched"] == sum(len(p.indices) for p in levels[0][1])


@pytest.mark.engine
@pytest.mark.parametrize("engine", ENGINES)
def test_a_creased_limb_bends_alike(workspace, engine):
    skin = landed(workspace, engine, True)["checks"]["skin"]
    assert skin["places_covered"] == skin["places"] and max(skin["pose_worst_mm"].values()) <= .5, skin
