"""M2-03: bevelled parts as each engine holds them, every triangle one to one, the near level and the far ones."""
import json
from pathlib import Path

import pytest

from engines.common import through
from greenware.bundle.read import read_bundle

PROGRAM = """from greenware import Asset, bevel, box, cut, cylinder, geom, hinge, loft, sweep


def build(p):
    a = Asset("bevel_study")
    case = a.part(cut(bevel(box(.6, .4, .3), .012), box(.2, 1, .1)), group="case", material="metal", at=(0, 0, .15))
    a.part(bevel(box(.6, .4, .05, at=(0, -.2, .025)), .01, segments=3), group="lid", material="wood", on=case,
           at=(0, .2, .15), moves=hinge("-x", (0, 90)))
    a.part(bevel(cylinder(.03, .05), .006, edges="top"), group="knob", material="stone", on=case, at=(.2, 0, .2))
    ell = [(0, 0), (.2, 0), (.2, .06), (.06, .06), (.06, .2), (0, .2)]
    a.part(bevel(loft([ell], .3), .008, edges="sides"), group="rail", material="metal", at=(.4, 0, 0))
    a.part(bevel(sweep((.03, .03), geom.arc(.1, 0, 180, samples=9, plane="xz")), .004), group="handle",
           material="metal", at=(0, -.25, .15))
    a.levels(count=4)
    return a
"""


@pytest.mark.engine
@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("unreal", "unity", "godot", "blender", "three")])
def test_bevelled_parts_land_alike(workspace, engine):
    program = Path("programs/bevel_study.gw.py")
    program.write_text(PROGRAM, encoding="utf-8")
    report = through(engine, str(program), "M2-03/bevels")
    levels = read_bundle(Path("out/bevel_study")).levels
    assert len(levels) == 4
    assert len(json.loads(Path(report["receipt"]).read_bytes())["levels"]) == 4
    assert report["checks"]["unmatched"] == 0 and report["checks"]["facing"] == 1
    assert report["checks"]["triangles"]["matched"] == sum(len(p.indices) for p in levels[0][1])
