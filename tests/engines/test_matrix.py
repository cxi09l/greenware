"""M0-07: `matrix` runs all five targets on one bundle and returns every receipt; a failure in any one
engine fails the operation and says which engine and which field."""
from __future__ import annotations

from pathlib import Path

import pytest

from engines.common import keep
from helpers import three_ways as tw
from helpers.three_ways import sdk, three_ways

pytestmark = [pytest.mark.engine]
ENGINES = ["unreal", "unity", "godot", "blender", "three"]


def test_all_five_alike_three_ways(workspace):
    built = sdk("build", program="programs/box.gw.py")
    result = tw.every_route("matrix", bundle=built["bundle"], engines=ENGINES)
    assert [e["engine"] for e in result["engines"]] == ENGINES
    for e in result["engines"]:
        assert e["ok"] and e["error"] is None and e["mismatches"] == [], e
    assert result["ok"] and result["sheet"] == "out/box/matrix/matrix.png"
    images = tw.LAST_IMAGES
    assert len(images) == 1, "over MCP the contact sheet comes back as one image"
    keep("M0-07", {"box.matrix.json": result, "box.matrix.png": Path(result["sheet"])})


def test_a_missing_engine_fails_the_matrix_by_name(workspace, monkeypatch):
    built = sdk("build", program="programs/box.gw.py")
    monkeypatch.setenv("GREENWARE_GODOT", str(workspace / "no-such-godot.exe"))
    result = three_ways("matrix", bundle=built["bundle"], engines=["blender", "godot"])
    blender, godot = result["engines"]
    assert blender["ok"] and not godot["ok"]
    assert godot["error"]["code"] == "ENGINE_NOT_FOUND" and "godot" in godot["error"]["message"]
    assert result["ok"] is False


def test_a_mismatch_names_its_field(workspace, monkeypatch):
    from greenware.matrix import run

    built = sdk("build", program="programs/box.gw.py")
    native_run = run.run_engine

    def extra_triangle(*args):
        receipt, seconds = native_run(*args)
        receipt["levels"][0]["triangles"] += 1
        return receipt, seconds

    monkeypatch.setattr(run, "run_engine", extra_triangle)
    result = sdk("matrix", bundle=built["bundle"], engines=["blender"])
    (blender,) = result["engines"]
    assert not result["ok"] and not blender["ok"]
    assert blender["mismatches"] == ["levels and triangles: [(0, 13)], expected [(0, 12)]"]


def test_unknown_engine_is_refused(workspace):
    built = sdk("build", program="programs/box.gw.py")
    result = three_ways("matrix", bundle=built["bundle"], engines=["cryengine"])
    assert result["error"]["code"] == "UNKNOWN_ENGINE"
