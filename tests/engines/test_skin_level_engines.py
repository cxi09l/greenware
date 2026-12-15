"""M2-12. Drive each imported level with the same skeleton and compare every sample."""
import json
from pathlib import Path
import shutil

import pytest

from engines.common import keep
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("three", "godot", "blender", "unity", "unreal")])
def test_ranger_changes_level_on_one_live_rig(workspace, engine):
    shutil.copy(Path(__file__).parents[1] / "fixtures" / "ranger.gw.py", workspace)
    built = sdk("build", program="ranger.gw.py")
    assert "bundle" in built, built
    folder = Path(built["bundle"])
    report = sdk("matrix", bundle=built["bundle"], engines=[engine])
    result, = report["engines"]
    dest = folder / "matrix" / engine
    keep("M2-12/" + engine, {"result.json": report, **{p.name: p for p in dest.glob("*.png")}})
    assert not result["error"], result["error"]
    assert result["ok"], result["mismatches"]
    native = json.loads(Path(result["receipt"]).read_bytes())
    skin = result["checks"]["skin"]
    assert skin["shared_skeleton"] and len(skin["far"]) == 2
    for proof in [skin, *skin["far"]]:
        assert proof["skinned_by"] == "engine"
        assert proof["places"] == proof["places_covered"]
        assert len(proof["pose_worst_mm"]) == 35 and max(proof["pose_worst_mm"].values()) <= .5
    assert native["levels"][0]["triangles"] >= 9000 and native["levels"][-1]["triangles"] < 2000
    assert len(native["switch"]["values"]) == 2
    assert all((dest / f"far-{i}.png").is_file() for i in (1, 2))
    bindings = [s["skeleton"] for s in [native["skin"], *native["skin"]["far"]]]
    keep("M2-12/" + engine, {"bindings.json": {"skeletons": bindings, "switch": native["switch"]}})
