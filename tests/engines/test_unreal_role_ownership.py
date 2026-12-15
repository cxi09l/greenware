"""A project's own role material survives a reimport in a saved Unreal scene; Greenware's own follows the bundle.

A reimport that turned leaf into a sheet replaced the project's own
MI_leaf in the mesh slot. Three fresh editor processes: place a solid shrub, reimport it as ribbons, reopen.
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
pytestmark = [pytest.mark.engine, pytest.mark.unreal]

SHRUB = """from greenware import Asset, box, ribbon


def build(p):
    a = Asset("shrub")
    a.part({shape}, group="leaf", material="leaf")
    a.part({shape}, group="branch", material="bark", at=(1, 0, 0))
    return a
"""


def test_a_projects_role_material_survives_a_reimport():
    exe = engine_path("unreal")
    runs = ROOT / "out" / "review-ribbon"
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="unreal-", dir=runs))
    bundles, fingerprints = {}, {}
    for key, shape in (("solid", "box(0.4, 0.3, 0.2)"), ("sheets", "ribbon(0.4, 0.2)")):
        program = run / key / "shrub.gw.py"
        program.parent.mkdir()
        program.write_text(SHRUB.format(shape=shape), encoding="utf-8")
        report = build(str(program), out=str(run / key / "out"))
        bundles[key], fingerprints[key] = str(Path(report.bundle).resolve()), report.fingerprint
    project = run / "RoleGate.uproject"
    (run / "Content").mkdir()
    project.write_text(json.dumps(UPROJECT), encoding="utf-8")
    script = ROOT / "tests" / "engines" / "unreal_role_ownership.py"
    steps = []
    for phase in ("place", "sheets", "reopen"):
        output, log = run / (phase + ".json"), run / (phase + ".log")
        args = {"phase": phase, "bundles": bundles, "output": str(output)}
        with log.open("w", encoding="utf-8") as stream:
            cmd = [str(exe), str(project), f"-ExecutePythonScript={script}", "-RenderOffScreen",
                   "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"]
            proc = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, timeout=900,
                                  env={**os.environ, "GREENWARE_ROLE_GATE": json.dumps(args)})
        assert output.exists(), f"{phase}: editor exited {proc.returncode} without a receipt; see {log}"
        result = json.loads(output.read_text(encoding="utf-8"))
        assert "error" not in result and proc.returncode == 0, (result, log)
        steps.append(result)
    place, sheets, reopen = (s["scene"] for s in steps)
    assert len({s["pid"] for s in steps}) == 3  # three cold editors
    assert steps[1]["before"] == place and reopen == sheets
    assert place["actor_guid"] == reopen["actor_guid"] and place["mesh"] == reopen["mesh"]
    assert place["actor_overrides"] == reopen["actor_overrides"] == 0  # the actor draws the mesh's slots
    assert place["triangles"] != reopen["triangles"]

    project_leaf = place["project_leaf"]
    assert project_leaf["object"].startswith("/Game/Greenware/Roles/MI_leaf.")
    assert project_leaf["parent"].startswith("/Game/RoleGate/ProjectLeafMaster.")
    assert not project_leaf["made_by_greenware"]  # found by name and bound, never tagged
    for scene in (place, reopen):
        assert scene["slots"]["leaf"] == project_leaf, "the project's MI_leaf lost its binding"
        assert scene["project_leaf"] == project_leaf
    assert place["slots"]["bark"]["object"].startswith("/Game/Greenware/Roles/MI_bark.")
    assert place["slots"]["bark"]["made_by_greenware"] and not place["slots"]["bark"]["two_sided"]
    assert reopen["slots"]["bark"]["object"].startswith("/Game/Greenware/Roles/MI_bark_TwoSided.")
    assert reopen["slots"]["bark"]["made_by_greenware"] and reopen["slots"]["bark"]["two_sided"]

    record = {"test": "tests/engines/test_unreal_role_ownership.py::test_a_projects_role_material_survives_a_reimport",
              "fingerprints": fingerprints, "map": "/Game/RoleGate/Shrub", "fresh_editor_processes": len(steps),
              "steps": steps}
    keep("review-ribbon", {"unreal-roles.json": record})
