"""Native switches and pictures of a painted hard surface."""
from pathlib import Path
import shutil

import pytest

from engines.common import keep, ROOT
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("three", "blender", "godot", "unity", "unreal")])
def test_the_casting_switches_twice(workspace, engine):
    shutil.copy(ROOT / "tests/fixtures/wharf_bollard.gw.py", workspace)
    result = sdk("build", program="wharf_bollard.gw.py")
    assert "bundle" in result, result
    folder = Path(result["bundle"])
    answer = sdk("matrix", bundle=str(folder), engines=[engine])
    row, = answer["engines"]
    path = folder / "matrix" / engine
    keep("M1-15/" + engine, {"result.json": answer, **{p.name: p for p in path.glob("*.png")}})
    assert not row["error"] and row["ok"], (row["error"], row["mismatches"])
    d1, d2 = row["checks"]["switch"]["distances_m"]
    assert 0 < d1 < d2
    assert (path / "far-2.png").is_file()
