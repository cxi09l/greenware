"""Regression tests for the process status and public SDK used by real consumers."""
import os
import subprocess
import sys

import pytest

from helpers.three_ways import three_ways


def test_missing_target_reports_failure_three_ways(workspace, monkeypatch):
    import greenware

    built = greenware.build(program="programs/box.gw.py")
    monkeypatch.setenv("GREENWARE_GODOT", str(workspace / "missing-godot"))
    result = three_ways("matrix", bundle=built.bundle, engines=["godot"])
    assert result["ok"] is False
    assert result["engines"][0]["error"]["code"] == "ENGINE_NOT_FOUND"


@pytest.mark.parametrize("load_internal_first", [False, True])
def test_public_matrix_remains_callable(workspace, load_internal_first):
    import greenware

    bundle = greenware.build(program="programs/box.gw.py").bundle
    script = """
import sys
import greenware
if sys.argv[1] == "True":
    from greenware.matrix import engines
from greenware import matrix
for _ in range(2):
    assert greenware.matrix is matrix
    report = greenware.matrix(bundle=sys.argv[2], engines=["godot"])
    assert report.engines[0].error["code"] == "ENGINE_NOT_FOUND"
"""
    env = {**os.environ, "GREENWARE_GODOT": str(workspace / "missing-godot")}
    subprocess.run([sys.executable, "-c", script, str(load_internal_first), bundle],
                   cwd=workspace, env=env, check=True)


def test_mcp_sends_the_sheet_or_the_one_engines_picture():
    """The matrix's pictures, as MCP sends them: one engine's own picture, or the contact sheet of several.
    The engine tests run the comparison through the SDK; this keeps the single-engine case covered."""
    from greenware.ops.matrix import EngineReport, MatrixResult

    def result(engines, sheet=""):
        return MatrixResult(bundle_generation="g", asset="box", bundle="out/box", ok=True, sheet=sheet,
                            engines=[EngineReport(engine=e, ok=True, picture=f"out/box/matrix/{e}/picture.png")
                                     for e in engines])

    assert result(["godot"]).pictures == ["out/box/matrix/godot/picture.png"]
    assert result(["godot", "blender"], sheet="out/box/matrix/matrix.png").pictures == ["out/box/matrix/matrix.png"]
