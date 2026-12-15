"""Godot refuses a bundle missing a level, and the scene it was imported into is untouched.

The adapter used to log the unreadable middle level and return a model of the rest; packed and saved, a fresh
Godot process reopened levels 0, 1 and 3. Two fresh processes now: one places the potted reeds, tries the
bundle without potted.2.glb, and saves; the other reopens the scene and retries the whole bundle."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pytest

from greenware.matrix.engines import engine_path
from helpers.three_ways import sdk

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.godot]


def test_a_bundle_missing_a_level_adds_nothing_and_a_retry_works(workspace):
    built = sdk("build", program="programs/potted.gw.py")
    good = workspace / built["bundle"]
    broken = workspace / "broken"
    shutil.copytree(good, broken)
    (broken / "potted.2.glb").unlink()
    project = workspace / "godot-project"
    shutil.copytree(ROOT / "importers" / "greenware-godot", project)
    shutil.copy(ROOT / "tests" / "engines" / "godot_partial.gd", project / "godot_partial.gd")
    (project / "project.godot").write_text('config_version=5\n\n[application]\nconfig/name="greenware-partial"\n',
                                           encoding="utf-8")
    steps = {}
    for phase in ("place", "reopen"):
        out = workspace / f"{phase}.json"
        proc = subprocess.run([str(engine_path("godot")), "--headless", "--path", str(project), "--script",
                               "res://godot_partial.gd", "--", phase, str(good), str(broken), str(out)],
                              capture_output=True, text=True, timeout=300)
        assert out.exists(), (phase, proc.returncode, proc.stdout[-3000:], proc.stderr[-3000:])
        steps[phase] = json.loads(out.read_text(encoding="utf-8"))
        steps[phase]["log"] = proc.stdout + proc.stderr
    place, reopen = steps["place"], steps["reopen"]
    assert place["pid"] != reopen["pid"]
    assert place["partial_returned"] is False
    assert "level 2, potted.2.glb, could not be read; nothing was imported" in place["log"]
    assert place["children"] == 1 and place["levels"] == [0, 1, 2, 3]
    assert place["packed"] == 0 and place["saved"] == 0  # OK
    assert reopen["children"] == 1 and reopen["levels"] == [0, 1, 2, 3]
    assert reopen["retry_levels"] == [0, 1, 2, 3]
