"""MS-10 (a proposal) in the engines: the pump's hinged stand-in is refused at build, and the same stand-in hung under
the rim, a part there at every level and with no joint of its own, builds and passes `matrix` in Blender and three.js
(the first dogfood check's pump built, then failed matrix: "the corners are malformed")."""
from __future__ import annotations

from pathlib import Path

import pytest

from engines.common import keep
from helpers.three_ways import sdk

pytestmark = [pytest.mark.engine]
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "far_only_joint" / "pump.gw.py"
JOINT = '\n           moves=hinge("y", (-30, 30)), key="handle")'


@pytest.mark.blender
@pytest.mark.three
def test_the_stand_in_under_the_rim_passes_matrix_in_blender_and_three(workspace):
    source = FIXTURE.read_text(encoding="utf-8")
    assert JOINT in source
    (workspace / "programs" / "pump.gw.py").write_text(source, encoding="utf-8")
    refused = sdk("build", program="programs/pump.gw.py")
    assert refused["error"]["code"] == "JOINT_NOT_AT_FULL_DETAIL", refused
    (workspace / "programs" / "pump.gw.py").write_text(source.replace(JOINT, ' key="handle")'), encoding="utf-8")
    built = sdk("build", program="programs/pump.gw.py")
    assert "error" not in built, built
    assert len(built["levels"]) == 3
    result = sdk("matrix", bundle=built["bundle"], engines=["blender", "three"])
    assert [e["engine"] for e in result["engines"]] == ["blender", "three"]
    for e in result["engines"]:
        assert e["ok"] and e["error"] is None and e["mismatches"] == [], e
    assert result["ok"]
    keep("MS-10", {"pump.matrix.json": result, "pump.matrix.png": Path(result["sheet"])})
