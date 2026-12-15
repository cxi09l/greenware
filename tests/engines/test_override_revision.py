"""A placement with hand-picked paint survives a revision with a missing or ambiguous surface."""
from pathlib import Path
import shutil
import subprocess

import pytest

import greenware
from engines.common import ROOT
from greenware.matrix.engines import engine_path

pytestmark = pytest.mark.engine
HERE = Path(__file__).parent

STAND = """from greenware import Asset, box, drop

def build(p):
    a = Asset("stand")
    a.part(box(.3, .3, 1), group="post", material="oak")
    a.part(box(.7, .05, .25), at=(0, -.18, .3), group="sign", material="oak")
    a.part(box(.08, .03, .08), at=(0, -.22, .3), group="crest", material="brass")
    a.levels(2, crest=drop(1))
    return a
"""


@pytest.fixture
def revisions(workspace):
    paths = []
    for name, program in [
        ("first", STAND),
        ("absent", STAND.replace("crest=drop(1)", "crest=drop(1), sign=drop(1)")),
        ("wider", STAND.replace("box(.7,", "box(.9,")),
    ]:
        result = greenware.build(program=f"programs/{name}/stand.gw.py", text=program, merge="group",
                                 out=f"builds/{name}")
        target = workspace / "game" / name
        greenware.export(bundle=result.bundle, out=str(target), runtime=True)
        paths.append(str(target))
    return paths


@pytest.mark.three
def test_three_keeps_the_override_on_its_original_level(revisions):
    result = subprocess.run(["node", str(HERE / "override_revision.mjs"), *revisions],
                            capture_output=True, text=True, timeout=90)
    assert result.returncode == 0 and "revised" in result.stdout, result.stderr


@pytest.mark.godot
def test_godot_keeps_the_override_on_its_original_level(workspace, revisions):
    project = workspace / "kiosk"
    shutil.copytree(ROOT / "importers/greenware-godot", project)
    shutil.copy(HERE / "override_revision.gd", project)
    (project / "project.godot").write_text('config_version=5\n[application]\nconfig/name="Kiosk"\n')
    for phase in ("place", "reopen"):
        result = subprocess.run([str(engine_path("godot")), "--headless", "--path", str(project), "--script",
                                 "res://override_revision.gd", "--", phase, *revisions],
                                capture_output=True, text=True, timeout=90)
        assert result.returncode == 0 and "SCRIPT ERROR" not in result.stderr, result.stderr
        if phase == "reopen":
            assert "revised" in result.stdout, result.stderr
            assert "sign" in result.stderr and "separate" in result.stderr, result.stderr
