"""MS-14 inside the engines: a folder a build that missed its targets wrote, out/<name>.failed/, is refused by the
Blender and Unreal importers with FAILED_BUNDLE naming the missed target, nothing is added to the scene or the
project, and a good bundle of the same asset still imports afterwards.

Blender: File > Import's transaction, the importer's own function, and the update of a placed copy, in one fresh
process. Unreal: the importer's import_bundle in one fresh editor. Unreal's update_placed.py needs a saved map with
a placed actor before it reads the bundle, and it imports through the same import_bundle, so it is not run here;
the update command refuses the folder before any editor starts (tests/test_failed_build.py)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from greenware.matrix.engines import engine_path
from helpers.three_ways import sdk

from engines.common import keep

pytestmark = pytest.mark.cold_editors  # failed bundles, each in a cold editor

ROOT = Path(__file__).resolve().parents[2]
MISSED = "level 0: 12 triangles, budget 11"
PROGRAM = """from greenware import Asset, box


def build(p):
    a = Asset("gate")
    a.part(box(.4, .3, .2), group="body", material="wood", at=(0, 0, .1))
    a.targets(triangles={{0: {budget}}})
    return a
"""


def _bundles(folder: Path) -> tuple[str, str]:
    """The failed folder and a good bundle of the same asset, each in its own out folder."""
    program = folder / "programs" / "gate.gw.py"
    program.parent.mkdir(parents=True, exist_ok=True)
    program.write_text(PROGRAM.format(budget=11), encoding="utf-8")
    missed = sdk("build", program=str(program), out=str(folder / "missed"))["error"]
    assert missed["code"] == "TARGET_FAILED" and missed["message"] == MISSED, missed
    program.write_text(PROGRAM.format(budget=12), encoding="utf-8")
    good = sdk("build", program=str(program), out=str(folder / "good"))
    assert "error" not in good, good
    # Model an exporter which kept writing beyond the last supported pair.
    # This uses the intact mesh. The importer must refuse the layout itself.
    bad = shutil.copytree(good["bundle"], folder / "overfull") / "gate.gw.json"
    side = json.loads(bad.read_bytes())
    side["behaviours"] = [{"name": "level_slide"}]
    names = ["phase", "kind", "wet", "part", "dry", "slide.x", "slide.y", "slide.z", "spare"]
    side["values"] = {n: {"set": i//2+1, "channel": "xy"[i % 2]} for i, n in enumerate(names)}
    bad.write_text(json.dumps(side), encoding="utf-8")
    return str((folder / "missed" / "gate.failed").resolve()), str(Path(good["bundle"]).resolve())


def _refusal(message: str) -> None:
    assert message.startswith("FAILED_BUNDLE: gate is what a build drew when it missed its targets"), message
    assert MISSED in message, message


@pytest.mark.engine
@pytest.mark.blender
def test_blender_refuses_a_failed_folder_and_adds_nothing(workspace):
    failed, good = _bundles(workspace)
    out = workspace / "blender.json"
    proc = subprocess.run([str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1",
                           "--python", str(ROOT / "tests" / "engines" / "blender_failed_bundle.py"), "--",
                           str(ROOT), str(out), failed, good], capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0 and out.exists(), (proc.returncode, proc.stdout[-3000:], proc.stderr[-3000:])
    report = json.loads(out.read_text(encoding="utf-8"))
    assert [s["step"] for s in report["steps"]] == ["import", "importer", "update"]
    for step in report["steps"]:
        assert step["refused"], step
        _refusal(step["message"])
        assert step["after"] == step["before"], step  # nothing added to the scene
    placed = report["placed"]
    for step in report["overfull"]:
        assert step["refused"] and "BAD_BUNDLE: no usable value channel for spare" in step["message"]
        assert step["after"] == step["before"]
    assert {s["step"] for s in report["overfull"]} == {"import", "update"}
    assert placed["meshes"] and placed["sidecar_after_update"] == placed["sidecar"]  # the good one, untouched
    keep("MS-14", {"blender-failed-bundle.json": report})


@pytest.mark.engine
@pytest.mark.unreal
def test_unreal_refuses_a_failed_folder_and_adds_nothing(workspace):
    from greenware.matrix.run import UPROJECT

    failed, good = _bundles(workspace)
    runs = ROOT / "out" / "review-failed-bundle"
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="unreal-", dir=runs))
    (run / "Content").mkdir()
    uproject = run / "FailedGate.uproject"
    uproject.write_text(json.dumps(UPROJECT), encoding="utf-8")
    output, log = run / "result.json", run / "editor.log"
    with log.open("w", encoding="utf-8") as stream:
        cmd = [str(engine_path("unreal")), str(uproject),
               f"-ExecutePythonScript={ROOT / 'tests' / 'engines' / 'unreal_failed_bundle.py'}", "-RenderOffScreen",
               "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"]
        proc = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, timeout=1500, env={
            **os.environ, "GREENWARE_FAILED_GATE": json.dumps({"failed": failed, "good": good, "output": str(output)})})
    assert output.exists(), f"editor exited {proc.returncode} without a result; see {log}"
    result = json.loads(output.read_text(encoding="utf-8"))
    assert "error" not in result and proc.returncode == 0, (result, log)
    _refusal(result["refused"] or "")
    assert result["overfull"].startswith("BAD_BUNDLE: no usable value channel for spare")
    assert result["added_by_refused"] == [], result  # nothing added to the project
    assert result["good"]["added"] and result["good"]["asset"].startswith("/Game/FailedGate/"), result
    keep("MS-14", {"unreal-failed-bundle.json": result})
