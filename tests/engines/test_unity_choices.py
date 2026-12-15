"""Exercise a saved Unity placement against incompatible and compatible revisions of one asset."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from conftest import ROOT
from engines.common import keep
from greenware.bundle.storage import path_lock
from greenware.matrix.engines import engine_path
from greenware.matrix.run import Runner, _unity_project, projects_dir
from helpers.three_ways import sdk

pytestmark = [pytest.mark.engine, pytest.mark.unity]
PROGRAM = """from greenware import Asset, box


def build(p):
    a = Asset("panel")
    a.part(box({width}, .1, .2), group="base", material="wood")
    a.part(box(.2, .1, .02), group="{trim}", material="wood", at=(0, 0, .11))
    a.part(box(.1, .1, .02), group="{cap}", material="wood", at=(0, 0, .13))
    return a
"""


def test_unity_preserves_material_choices_on_revision(workspace):
    program = workspace / "programs" / "panel.gw.py"
    bundles = []
    for name, width, trim, cap in [("original", .4, "trim", "cap"), ("missing", .6, "rim", "cap"),
                                  ("wider", .7, "trim", "tip")]:
        program.write_text(PROGRAM.format(width=width, trim=trim, cap=cap), encoding="utf-8")
        result = sdk("build", program=str(program), out=name, merge="group")
        assert "bundle" in result, result
        bundles.append(str(Path(result["bundle"]).resolve()))

    exe = engine_path("unity")
    log, out = workspace / "unity.log", workspace / "choices.json"
    with path_lock(projects_dir() / "unity-matrix", "engine-project"):
        project = _unity_project(Runner("unity", workspace), exe, ROOT / "importers")
        script = project / "Assets" / "Editor" / "UnityChoices.cs"
        script.parent.mkdir(parents=True, exist_ok=True)
        meta = script.with_suffix(".cs.meta")
        assert not script.exists() and not meta.exists()
        shutil.copy(Path(__file__).with_name("unity_choices.cs"), script)
        try:
            run = subprocess.run([str(exe), "-batchmode", "-projectPath", str(project), "-executeMethod",
                                  "UnityChoices.Run", "-choices", *bundles, str(out), "-logFile", str(log)],
                                 timeout=1800)
            assert run.returncode == 0 and out.is_file(), log.read_text(encoding="utf-8", errors="replace")[-4000:]
        finally:
            script.unlink(missing_ok=True)
            meta.unlink(missing_ok=True)

    report = json.loads(out.read_bytes())
    for case, reason in [("missing", "missing"), ("source", "ambiguous"), ("destination", "ambiguous")]:
        assert all(word in report[case] for word in ["trim", reason, "import separately"]), report
    for case, reason in [("alias", "ambiguous"), ("source_alias", "ambiguous"), ("outside", "outside"),
                         ("source_outside", "outside"),
                         ("nested", "outside"), ("duplicate", "ambiguous"), ("invalid_index", "missing")]:
        assert reason in report[case] and "import separately" in report[case], report
    assert report["coincident"] and report["cleared"], report
    assert report["original"] == pytest.approx(.4)
    assert report["revised"] == pytest.approx(.7)
    assert report["preserved"] and report["atomic"] and report["reopened"], report
    keep("M1-12", {"unity-choices.json": report})
