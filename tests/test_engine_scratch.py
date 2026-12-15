"""A second installed editor cannot upgrade the first one's scratch project."""
import json
import os
import sys
from pathlib import Path

import pytest

from greenware.errors import GreenwareError
from greenware.matrix import locations
from greenware.matrix.engines import ENGINES, engine_path
from greenware.matrix.run import Runner, _unity_project
from scripts.check_engines import DEFAULT, pin_engines


def test_all_selects_the_local_studio_checks_on_windows(tmp_path, monkeypatch):
    assert ("roblox" in DEFAULT) == (sys.platform == "win32")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(os, "environ", {})
    Path("engines.local.json").write_text(json.dumps({"roblox": sys.executable}))
    pin_engines(["roblox"])
    assert os.environ["GREENWARE_ROBLOX"] == str(Path(sys.executable).resolve())


def test_unity_projects_follow_the_editor_even_after_an_in_place_replacement(tmp_path, monkeypatch):
    monkeypatch.setenv("GREENWARE_ENGINE_PROJECTS", str(tmp_path))
    runner = Runner("unity", tmp_path)
    made = []

    def create(command, stage):
        project = Path(command[command.index("-createProject") + 1])
        (project / "ProjectSettings").mkdir(parents=True)
        (project / "Packages").mkdir()
        (project / "Packages/manifest.json").write_text(json.dumps({"dependencies": {"module": str(command[0])}}))
        made.append(project)
        return 0

    monkeypatch.setattr(runner, "run", create)
    one, two = (tmp_path / name for name in ("stable.exe", "preview.exe"))
    one.write_bytes(b"one")
    two.write_bytes(b"two")
    stable = _unity_project(runner, one, tmp_path)
    before = (stable / "Packages/manifest.json").read_bytes()
    assert _unity_project(runner, two, tmp_path) != stable
    assert _unity_project(runner, one, tmp_path) == stable
    one.write_bytes(b"replacement")
    assert _unity_project(runner, one, tmp_path) != stable
    assert len(made) == 3
    assert (stable / "Packages/manifest.json").read_bytes() == before


def test_gate_uses_the_configured_editor_inside_a_fresh_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(os, "environ", os.environ.copy())
    for engine in (*ENGINES, "chrome"):
        monkeypatch.delenv("GREENWARE_" + engine.upper(), raising=False)
    monkeypatch.setenv("GREENWARE_GODOT", "deliberately-missing")
    Path("engines.local.json").write_text(json.dumps({"unity": sys.executable, "chrome": sys.executable}))
    pin_engines(["unity", "three"])
    assert os.environ["GREENWARE_GODOT"] == "deliberately-missing"
    project = tmp_path / "another"
    (project / ".greenware").mkdir(parents=True)
    (project / ".greenware/workspace.json").write_text('{"greenware":"workspace-1","name":"new"}')
    monkeypatch.chdir(project)
    for engine in ("three", "unity"):
        assert engine_path(engine) == Path(sys.executable).absolute()


def test_a_missing_selected_program_stops_the_gate_before_discovery(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GREENWARE_UNITY", raising=False)
    Path("engines.local.json").write_text('{"unity":"missing.exe"}')
    monkeypatch.setattr(locations, "installed", lambda *a, **kw: Path(sys.executable))
    with pytest.raises(GreenwareError) as exc:
        pin_engines(["unity"])
    assert exc.value.code == "ENGINE_NOT_FOUND"
