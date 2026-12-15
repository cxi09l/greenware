"""Native imports of a smoothed and remeshed outdoor prop."""
import shutil
from importlib.util import find_spec
from pathlib import Path

import pytest

from engines.common import ROOT, keep
from helpers.three_ways import sdk

pytestmark = [pytest.mark.engine, pytest.mark.skipif(find_spec("igl") is None, reason="needs the skin extra")]


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ("three", "blender")])
def test_the_weathered_rock_is_closed_and_painted(workspace, engine):
    shutil.copy(ROOT / "tests/fixtures/moraine.gw.py", workspace)
    result = sdk("build", program="moraine.gw.py")
    assert "bundle" in result, result
    folder = Path(result["bundle"])
    answer = sdk("matrix", bundle=str(folder), engines=[engine])
    row, = answer["engines"]
    path = folder / "matrix" / engine
    keep("M2-14/" + engine, {"result.json": answer, **{p.name: p for p in path.glob("*.png")}})
    assert row["ok"] and not row["error"], row["mismatches"]
