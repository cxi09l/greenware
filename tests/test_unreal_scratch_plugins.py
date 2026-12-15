"""Greenware's temporary Unreal projects need geometry support, never a marketplace client."""
import json
from pathlib import Path

from greenware.matrix.run import Runner, UPROJECT, _unreal


def test_new_scratch_projects_opt_out_of_the_optional_store():
    plugins = {p["Name"]: p["Enabled"] for p in UPROJECT["Plugins"]}
    assert plugins["Fab"] is False
    assert all(plugins[name] for name in ("PythonScriptPlugin", "GeometryScripting", "EditorScriptingUtilities"))


def test_reused_unreal_projects_skip_fab_without_rewriting_the_project(tmp_path, monkeypatch):
    monkeypatch.setenv("GREENWARE_ENGINE_PROJECTS", str(tmp_path))
    folder = tmp_path / "unreal-matrix"
    folder.mkdir()
    path = folder / "GreenwareMatrix.uproject"
    original = b'{"FileVersion": 3, "Description": "Earlier scratch project"}'
    path.write_bytes(original)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "case.gw.json").write_text(json.dumps({"asset": "case"}))
    runner = Runner("unreal", tmp_path)
    launches = []

    def record(command, stage, env):
        launches.append(command)
        return 0

    monkeypatch.setattr(runner, "run", record)
    _unreal(runner, Path("editor"), bundle, tmp_path)
    command, = launches
    assert command[1] == str(path)
    assert "-DisablePlugins=Fab" in command
    assert "-EnablePlugins=EditorToolset,PhysicsToolsets" in command
    assert path.read_bytes() == original
