"""A project that imported Greenware before M1-01 takes painted and skinned bundles.

The 2 December Windows check found it: the shared matrix project held a base material made by the importer
before M1-01, and every painted or skinned Unreal import stopped while checking it. Three fresh editor processes:
make the older base material, import a skinned and a fixed painted bundle twice over, and check that vertex
colour is bound into it once and stays bound.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile

import pytest

from greenware.matrix.engines import engine_path
from greenware.matrix.run import UPROJECT
from greenware.ops.build import build

from engines.common import keep

ROOT = Path(__file__).resolve().parents[2]
VANE = ROOT / "tests" / "fixtures" / "freeform" / "vane.gw.py"
pytestmark = [pytest.mark.engine, pytest.mark.unreal]


def test_an_older_projects_base_material_takes_vertex_colour_once():
    exe = engine_path("unreal")
    runs = ROOT / "out" / "older-material"
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="unreal-", dir=runs))
    bundles = {mode: str(Path(build(str(VANE), params={"mode": mode}, out=str(run / mode)).bundle).resolve())
               for mode in ("skin", "fixed")}
    project = run / "OlderMaterial.uproject"
    (run / "Content").mkdir()
    project.write_text(json.dumps(UPROJECT), encoding="utf-8")
    script = ROOT / "tests" / "engines" / "unreal_older_material.py"
    steps = []
    for phase in ("older", "import", "again"):
        output, log = run / (phase + ".json"), run / (phase + ".log")
        args = {"phase": phase, "bundles": bundles, "output": str(output)}
        with log.open("w", encoding="utf-8") as stream:
            cmd = [str(exe), str(project), f"-ExecutePythonScript={script}", "-RenderOffScreen",
                   "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"]
            proc = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, timeout=900,
                                  env={**os.environ, "GREENWARE_OLDER_MATERIAL": json.dumps(args)})
        assert output.exists(), f"{phase}: editor exited {proc.returncode} without a receipt; see {log}"
        result = json.loads(output.read_text(encoding="utf-8"))
        assert "error" not in result and proc.returncode == 0, (result, log)
        steps.append(result)
    older, first, again = (s["material"] for s in steps)
    assert len({s["pid"] for s in steps}) == 3  # three cold editors
    scalars = {"MP_METALLIC": "Metallic", "MP_ROUGHNESS": "Roughness"}
    assert older == {"base_colour": "MaterialExpressionVectorParameter", "base_colour_inputs": [],
                     "colour_parameter": None, "scalars": scalars, "expressions": 3, "skeletal": True}
    bound = {"base_colour": "MaterialExpressionMultiply",
             "base_colour_inputs": ["MaterialExpressionVectorParameter", "MaterialExpressionVertexColor"],
             "colour_parameter": "BaseColor", "scalars": scalars, "expressions": 5, "skeletal": True}
    assert first == bound and again == bound  # bound once, in place, and kept
    for step in steps[1:]:
        assert [i["class"] for i in step["imported"]] == ["SkeletalMesh", "StaticMesh"], step["imported"]

    record = {"test": "tests/engines/test_unreal_older_material.py::"
                      "test_an_older_projects_base_material_takes_vertex_colour_once",
              "fresh_editor_processes": len(steps), "steps": steps}
    keep("M1-01", {"unreal-older-material.json": record})
