"""An engine must switch actual nodes before it can report damage support."""
from pathlib import Path
import shutil

import pytest

from engines.common import keep, ROOT
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("three", "blender", "godot", "unity", "unreal")])
def test_switch_the_crate_then_restore_its_lid(workspace, engine):
    shutil.copy(ROOT / "tests/fixtures/orange_crate.gw.py", workspace)
    result = sdk("build", program="orange_crate.gw.py")
    assert "bundle" in result, result
    folder = Path(result["bundle"])
    answer = sdk("matrix", bundle=str(folder), engines=[engine])
    row, = answer["engines"]
    path = folder / "matrix" / engine
    keep("M2-13/" + engine, {"result.json": answer, **{p.name: p for p in path.glob("*.png")}})
    assert not row["error"] and row["ok"], (row["error"], row["mismatches"])
    assert row["checks"]["gameplay"]["damage"] == ["intact", "broken"]



@pytest.mark.unreal
def test_readback_when_every_mesh_belongs_to_a_state(workspace):
    shutil.copy(ROOT / "tests/fixtures/switch_case.gw.py", workspace)
    result = sdk("build", program="switch_case.gw.py")
    assert "bundle" in result, result
    folder = Path(result["bundle"])
    answer = sdk("matrix", bundle=str(folder), engines=["unreal"])
    row, = answer["engines"]
    path = folder / "matrix" / "unreal"
    keep("M2-13/unreal-all", {"result.json": answer, **{p.name: p for p in path.glob("*.png")}})
    assert not row["error"] and row["ok"], (row["error"], row["mismatches"])
    gp = row["checks"]["gameplay"]
    assert gp["damage"] == ["intact", "broken"]
    assert {"mass_kg", "surface", "project"} <= gp["kept"].keys()
