"""A direct Unreal import must validate all levels before touching the project."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

import pytest

from engines.common import keep
from engines.first_asset_cases import BAD_CASES, first_cases
from greenware.matrix.engines import engine_path
from greenware.matrix.run import UPROJECT
from greenware.ops.build import build

HERE = Path(__file__).resolve().parent
pytestmark = [pytest.mark.engine, pytest.mark.unreal]


def _expected(path):
    raw = path.read_bytes()
    return {"file": path.name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def test_unreal_checks_each_level_before_the_first_import(workspace):
    cases = first_cases(workspace).resolve()
    figure = Path(build("programs/figure.gw.py", out=str(workspace / "skin")).bundle).resolve()
    runs = HERE.parents[1] / "out" / "first-load"
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="unreal-", dir=runs))
    (run / "Content").mkdir()
    project = run / "FirstLoad.uproject"
    project.write_text(json.dumps(UPROJECT), encoding="utf-8")
    output, log = run / "result.json", run / "editor.log"
    args = {"cases": str(cases), "bad": BAD_CASES, "figure": str(figure), "output": str(output)}
    with log.open("w", encoding="utf-8") as stream:
        cmd = [str(engine_path("unreal")), str(project), f"-ExecutePythonScript={HERE / 'unreal_first_load.py'}",
               "-EnablePlugins=EditorToolset,PhysicsToolsets",
               "-RenderOffScreen", "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"]
        proc = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, timeout=1500,
                              env={**os.environ, "GREENWARE_FIRST_LOAD": json.dumps(args)})
    assert output.exists(), f"editor exited {proc.returncode} without a receipt, see {log}"
    result = json.loads(output.read_bytes())
    assert "error" not in result and proc.returncode == 0, (result, log)
    for case in BAD_CASES:
        step = result[case]
        assert step["message"].startswith("BAD_BUNDLE:"), step
        assert ("sidecar" if case in ("relinked", "misnamed") else "inventory") in step["message"], step
        assert step["loaded"] == [] and step["project"] == result["before"], step
    for case in ("good", "runtime"):
        step = result[case]
        side = json.loads((cases / case / "bench.gw.json").read_bytes())
        assert step["path"] == f"/Game/FirstLoad/{case}/bench/bench.bench", step
        assert step["width_cm"] == pytest.approx(140.0, abs=.01), step
        assert step["triangles"] == [level["triangles"] for level in side["levels"]]
        assert step["loaded"] == [_expected(cases / case / name)
                                  for name in ("bench.glb", "bench.1.glb", "bench.2.glb")]
    assert result["skin"]["detached"] and result["skin"]["skeletal"]
    assert result["skin"]["loaded"] == [_expected(figure / "figure.glb")]
    keep("first-load", {"unreal.json": result})
