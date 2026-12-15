"""M1-01. Inspect the engine's native colours, including across UV seams on a hinged or skinned mesh."""
from pathlib import Path
import json
import shutil

import pytest

from greenware.bundle.read import read_bundle
from greenware.matrix.corners import compare_corners, compare_triangles, engine_corners, moved_corners
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/freeform/vane.gw.py"


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("unreal", "unity", "godot", "blender", "three")])
@pytest.mark.parametrize("mode", ["fixed", "moving", "skin"])
def test_mesh_colours_follow_indexed_corners(workspace, engine, mode):
    shutil.copy2(FIXTURE, workspace / "programs")
    built = sdk("build", program="programs/vane.gw.py", params={"mode": mode})
    report = sdk("matrix", bundle=built["bundle"], engines=[engine])
    assert report["ok"], report["engines"]
    (native,) = report["engines"]
    checks = native["checks"]
    assert checks["triangles"]["color_corners"] == 42
    assert checks["triangles"]["matched"] == 14 and checks["facing"] == 1
    assert {k for k in ("ink", "edge", "wear") if checks["values_worst"][k] <= 1e-6} == {"ink", "edge", "wear"}
    raw = json.loads(Path(native["receipt"]).read_text(encoding="utf8"))
    if mode == "skin":
        assert checks["skin"]["skinned_by"] == "engine"
    if mode == "moving":
        (joint,) = raw["joints"]
        bundle = read_bundle(Path(built["bundle"]))
        assert len(joint["moved"]) == 2
        for pose in joint["moved"]:
            expected = moved_corners(bundle, joint["node"], pose["at"])
            observed = engine_corners(engine, pose["corners"])
            issues, counts = compare_triangles(engine, observed, expected, bundle.sidecar["values"])
            assert not issues and counts["color_corners"] == 6, (issues, counts)
    assert Path(native["picture"]).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    colors = raw["corners"]["color"]
    painted = [i for i, c in enumerate(colors) if min(c) < .99]
    assert len(painted) == 6
    colors[painted[0]][3] = .12
    mismatch, _ = compare_corners(engine, raw, read_bundle(Path(built["bundle"])))
    assert any("COLOR_0" in error for error in mismatch), mismatch
