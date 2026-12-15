"""Edits baked into a saved native mesh survive a revision attempt."""
import json
from pathlib import Path
import subprocess

import pytest

from engines.test_blender_saved_update import DRAWER_UNIT
from greenware.matrix.engines import engine_path
from greenware.ops.build import build

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.blender]


def test_saved_mesh_edits_and_legacy_original_verification(workspace):
    program = workspace / "programs/drawer_unit.gw.py"
    program.write_text(DRAWER_UNIT, encoding="utf-8")
    a, c = (next(Path(build(str(program), params={"width": width}, out=str(workspace / name)).bundle).glob("*.gw.json"))
            for name, width in (("A", 0.4), ("C", 0.8)))
    script = Path(__file__).with_name("blender_mesh_edits.py")
    imports = ROOT / "importers/greenware-blender"

    def run(phase, scene):
        report = workspace / (phase + ".json")
        cmd = [str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1",
               "--python", str(script), "--", str(imports), phase, str(scene), str(a), str(c), str(report)]
        proc = subprocess.run(cmd, capture_output=True, timeout=150)
        assert proc.returncode == 0, (proc.stdout[-5000:], proc.stderr[-2000:])
        return json.loads(report.read_text(encoding="utf-8"))

    scene = workspace / "edited.blend"
    run("edit", scene)
    edited = run("reopen", scene)["scene"]
    assert edited["widths"] == [0.8, 0.6, 0.8] and edited["root_scale"] == [1, 1, 1]
    rejected = run("attempt", scene)
    assert "would discard edits" in rejected["error"] and rejected["scene"] == edited
    assert run("reopen", scene)["scene"] == edited

    scene = workspace / "legacy.blend"
    run("legacy", scene)
    original = run("reopen", scene)["scene"]
    for phase, reason in (("no-original", "original .gw.json"), ("wrong-original", "original bundle differs")):
        rejected = run(phase, scene)
        assert reason in rejected["error"] and rejected["scene"] == original
    verified = run("verified", scene)
    assert verified["status"] == ["FINISHED"] and verified["scene"]["widths"] == [0.8, 0.3, 0.4]
    assert all(current == recorded for current, recorded in verified["scene"]["meshes"].values())
    assert run("reopen", scene)["scene"] == verified["scene"]
