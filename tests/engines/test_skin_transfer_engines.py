"""MS-18. Compare the worn jacket, trousers, skin and rigid boots throughout the test clip."""
from __future__ import annotations

from importlib.util import find_spec
from pathlib import Path

import pytest

from engines.common import through
from test_skin_transfer import PROGRAM, SOURCE

pytestmark = [pytest.mark.engine, pytest.mark.skipif(
    find_spec("igl") is None, reason="garment weight transfer needs the optional extra 'skin'")]


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("blender", "three", "godot", "unity", "unreal")])
def test_the_jacket_and_trousers_follow_the_same_bends_in(workspace, engine):
    Path(PROGRAM).write_text(SOURCE, encoding="utf-8")
    report = through(engine, PROGRAM, "MS-18")
    checks = report["checks"]["skin"]
    assert checks["skinned_by"] in ("engine", "receipt"), checks
    assert checks["places_covered"] == checks["places"] and checks["vertices"] >= checks["places"] > 1800, checks
    # Hips, spine, head and six bones per side. Both limits for every bone plus the combined pose.
    assert len(checks["pose_worst_mm"]) == 2 * 15 + 1, checks
    assert max(checks["pose_worst_mm"].values()) <= 0.5, checks
    assert checks["bone_rest_worst_mm"] <= 0.1 and checks["bone_pose_worst_mm"] <= 0.5, checks
