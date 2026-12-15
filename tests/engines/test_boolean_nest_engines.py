"""M2-04: Booleans of every closed kind, nested and bevelled, as each engine holds them, every triangle one to one."""
import json
from pathlib import Path

import pytest

from engines.common import through
from greenware.bundle.read import read_bundle

PROGRAM = """from greenware import Asset, bevel, box, capsule, cut, cylinder, hinge, intersect, join, loft, revolve, sphere, stem, sweep, tube


def build(p):
    a = Asset("boolean_study")
    block = join(bevel(box(.5, .3, .2), .01), tube(.25, .06, bend=20), loft([(.3, .2), (.15, .1)], .2))
    holes = join(cylinder(.03, 1, axis="+x", at=(-.5, .02, 0)), box(.1, 1, .05), at=(0, 0, -.03))
    case = a.part(bevel(cut(block, holes), .003), group="case", material="metal", at=(0, 0, .2))
    cup = cut(revolve([(0, 0), (.06, 0), (.08, .1), (0, .1)]), capsule(.05, .2, at=(0, 0, .06)))
    a.part(bevel(join(cup, sweep((.02, .02), [(.06, 0, .03), (.14, 0, .05), (.07, 0, .07)])), 0.0006, segments=1),
           group="cup", material="stone", on=case, at=(.4, 0, -.2))
    a.part(bevel(cut(intersect(sphere(.1), box(.15, .15, .15)), stem(.4, .03, sides=6, at=(0, 0, -.2))), .003), group="bead",
           material="wood", on=case, at=(-.4, 0, 0), moves=hinge("x", (0, 60)))
    a.levels(count=3)
    return a
"""


@pytest.mark.engine
@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("unreal", "unity", "godot", "blender", "three")])
def test_nested_booleans_land_alike(workspace, engine):
    program = Path("programs/boolean_study.gw.py")
    program.write_text(PROGRAM, encoding="utf-8")
    report = through(engine, str(program), "M2-04/booleans")
    levels = read_bundle(Path("out/boolean_study")).levels
    assert len(levels) == 3
    assert len(json.loads(Path(report["receipt"]).read_bytes())["levels"]) == 3
    assert report["checks"]["unmatched"] == 0 and report["checks"]["facing"] == 1
    assert report["checks"]["triangles"]["matched"] == sum(len(p.indices) for p in levels[0][1])
