"""MS-09. Discovery is local, belongs to the workspace and never starts an editor."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import pytest

import greenware
from greenware.errors import GreenwareError
from greenware.matrix import engines, locations
from helpers import three_ways as tw


def _program(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"never execute this file")
    path.chmod(0o700)
    return path


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("BLENDER", "GODOT", "UNITY", "UNREAL", "CHROME", "ROBLOX", "IMPORTERS"):
        monkeypatch.delenv("GREENWARE_" + name, raising=False)
    return tmp_path


def test_init_records_just_what_it_can_locate_and_uses_fresh_paths(fresh, monkeypatch):
    first = _program(fresh / "Editors/blender")
    offered = {"blender": first}
    monkeypatch.setattr(locations, "_usual", lambda name: [offered[name]] if name in offered else [])
    result = greenware.init(path="new", targets=["blender"])
    assert list(result.engine_paths) == ["blender"]
    assert result.engine_paths["blender"] in result.text() and "found" in result.text()
    marker = fresh / "new/.greenware/workspace.json"
    data = json.loads(marker.read_text(encoding="utf-8"))
    assert result.engine_paths == data["engine_paths"]
    forged = _program(fresh / "new/pretend.exe")
    data["engine_paths"] = {"blender": str(forged), "three": str(forged)}
    marker.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.chdir(fresh / "new/programs")
    assert engines.engine_path("blender") == first
    offered["blender"] = second = _program(fresh / "Tools/blender")
    assert engines.engine_path("blender") == second
    offered["blender"] = forged
    with pytest.raises(GreenwareError, match="blender is not set up") as refusal:
        engines.engine_path("blender")
    assert "GREENWARE_BLENDER" in refusal.value.next
    assert '{"blender": "<that path>"}' in refusal.value.next
    assert "blender" not in greenware.discover(capabilities=True).capabilities["targets"]["runnable"]


def test_init_does_not_change_whose_project_controls_settings(fresh, monkeypatch):
    repo = fresh / "elsewhere"
    repo.mkdir()
    monkeypatch.setattr(engines, "REPO", repo)
    (repo / "engines.local.json").write_text('{"godot": "absent"}', encoding="utf-8")
    editor = _program(fresh / "usual/Godot")
    monkeypatch.setattr(locations, "_usual", lambda name: [editor] if name == "godot" else [])
    with pytest.raises(GreenwareError, match="absent"):
        engines.engine_path("godot")
    greenware.init(path="new")
    monkeypatch.chdir(fresh / "new/programs")
    assert engines.engine_path("godot") == editor
    settings = fresh / "new/engines.local.json"
    settings.write_text(json.dumps({"godot": sys.executable}), encoding="utf-8")
    assert engines.engine_path("godot") == Path(sys.executable)
    monkeypatch.setenv("GREENWARE_GODOT", "missing_godot")
    with pytest.raises(GreenwareError, match="missing_godot"):
        engines.engine_path("godot")
    monkeypatch.delenv("GREENWARE_GODOT")
    settings.write_text('{"godot": "missing_local"}', encoding="utf-8")
    with pytest.raises(GreenwareError, match="missing_local"):
        engines.engine_path("godot")


def test_discovery_tries_newest_and_ignores_directories(fresh, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("ProgramFiles", str(fresh))
    for version in ("5.10", "5.9"):
        _program(fresh / f"Blender Foundation/Blender {version}/blender.exe")
    (fresh / "Blender Foundation/Blender 6.1/blender.exe").mkdir(parents=True)
    assert locations.installed("blender") == fresh / "Blender Foundation/Blender 5.10/blender.exe"


def test_relative_and_project_search_paths_cannot_supply_the_engine(fresh, monkeypatch):
    root = fresh / "work"
    suffix = ".exe" if sys.platform == "win32" else ""
    _program(root / "bin" / ("blender" + suffix))
    _program(fresh / "tools" / ("blender" + suffix))
    acceptable = _program(fresh / "editors" / ("blender" + suffix))
    monkeypatch.setenv("ProgramFiles", str(fresh / "missing"))
    monkeypatch.setenv("PATH", os.pathsep.join((".", "", "tools", str(root / "bin"), str(acceptable.parent))))
    monkeypatch.setattr(sys, "platform", "win32" if suffix else "other")
    if not suffix:
        monkeypatch.setenv("HOME", str(fresh))
    assert locations.installed("blender", root=root) == acceptable


def test_capabilities_require_both_the_program_and_its_importer_across_routes(fresh, monkeypatch):
    result = tw.sdk("init", path="new")
    assert "engine_paths" in result
    monkeypatch.chdir(fresh / "new")
    for name in ("BLENDER", "CHROME", "ROBLOX"):
        monkeypatch.setenv("GREENWARE_" + name, sys.executable)
    monkeypatch.setenv("GREENWARE_GODOT", "stale")
    caps = tw.every_route("discover", capabilities=True)["capabilities"]
    assert set(caps["targets"]["runnable"]) >= {"blender", "three", "roblox"}
    assert not caps["engines"]["godot"] and "godot" not in caps["targets"]["runnable"]
    (fresh / "partial/shared").mkdir(parents=True)
    monkeypatch.setenv("GREENWARE_IMPORTERS", str(fresh / "partial"))
    partial = tw.sdk("discover", capabilities=True)["capabilities"]
    assert partial["engines"]["blender"] and partial["targets"]["runnable"] == ["roblox"]


def test_root_settings_are_resolved_at_the_root_per_key(fresh, monkeypatch):
    greenware.init(path="new")
    root = fresh / "new"
    actual = _program(root / "blender.exe")
    _program(root / "programs/blender.exe")
    (root / "engines.local.json").write_text('{"blender":"./blender.exe","godot":"absent.exe"}', encoding="utf-8")
    child = root / "programs"
    monkeypatch.chdir(child)
    (child / "engines.local.json").write_text('{"unity":"./editor.exe"}', encoding="utf-8")
    assert engines.engine_path("blender") == actual
    with pytest.raises(GreenwareError, match="absent.exe"):
        engines.engine_path("godot")
    monkeypatch.setenv("GREENWARE_BLENDER", str(root / "pyproject.toml"))
    with pytest.raises(GreenwareError, match="not an executable program"):
        engines.engine_path("blender")


def test_chrome_alone_is_insufficient_without_the_three_extra(fresh, monkeypatch):
    monkeypatch.setenv("GREENWARE_CHROME", sys.executable)
    monkeypatch.setitem(sys.modules, "playwright", None)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    caps = tw.sdk("discover", capabilities=True)["capabilities"]
    assert caps["engines"]["three"] and "three" not in caps["targets"]["runnable"]


def test_only_an_explicit_windows_environment_override_can_name_a_launcher(fresh, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    path = _program(fresh / "studio tools.cmd")
    assert not locations.executable(path)
    assert locations.executable(path, explicit_launcher=True)
    assert not locations.executable(_program(fresh / "data.txt"), explicit_launcher=True)
    monkeypatch.setenv("GREENWARE_BLENDER", str(path))
    assert engines.engine_path("blender") == path
