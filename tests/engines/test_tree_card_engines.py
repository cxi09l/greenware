"""The engine loads the card's four faces, second material and masked image."""
from pathlib import Path
import shutil

import pytest

from engines.common import keep, ROOT
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("three", "blender", "godot", "unity", "unreal")])
def test_the_fir_changes_to_its_baked_cards(workspace, engine):
    shutil.copy(ROOT / "tests/fixtures/ridge_fir.gw.py", workspace)
    result = sdk("build", program="ridge_fir.gw.py")
    assert "bundle" in result, result
    folder = Path(result["bundle"])
    answer = sdk("matrix", bundle=str(folder), engines=[engine])
    row, = answer["engines"]
    path = folder / "matrix" / engine
    keep("MV-04/" + engine, {"result.json": answer, **{p.name: p for p in path.glob("*.png")}})
    assert not row["error"] and row["ok"], (row["error"], row["mismatches"])
    assert len(row["checks"]["switch"]["distances_m"]) == 2
    assert (path / "far-2.png").is_file()
