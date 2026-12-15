"""Import the same lamp and building on each editor, including the moving head and door."""
import json
from pathlib import Path

import pytest

from engines.common import through
from greenware.bundle.read import read_bundle
from test_solid_examples import BUDGET, example


@pytest.mark.engine
@pytest.mark.parametrize("name", BUDGET)
@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("unreal", "unity", "godot", "blender", "three")])
def test_rounds_and_trims_reach_the_engine(workspace, engine, name):
    report = through(engine, example(name), "M2-10/" + name)
    levels = read_bundle(Path("out") / name).levels
    assert len(levels) == 3
    assert len(json.loads(Path(report["receipt"]).read_bytes())["levels"]) == 3
    checks = report["checks"]
    assert checks["unmatched"] == 0 and checks["facing"] == 1
    assert checks["triangles"]["matched"] == sum(len(p.indices) for p in levels[0][1])
