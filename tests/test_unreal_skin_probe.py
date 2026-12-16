"""Check file installation separately from loading the compiled probe in Unreal."""
import json
import shutil
from pathlib import Path

import pytest

from greenware.unreal_probe import install


@pytest.fixture(autouse=True)
def probe_files(tmp_path, monkeypatch):
    """Use the local Win64 build when present. Public distributions supply only source."""
    from greenware import unreal_probe

    # These tests exercise PACKAGE against a simulated editor, independent of user settings.
    monkeypatch.delenv(unreal_probe.BUILT, raising=False)
    if (unreal_probe.PACKAGE / "Binaries/Win64").exists():
        return  # An incomplete local build should fail the tests.

    package = tmp_path / unreal_probe.NAME
    for relative in unreal_probe.SOURCE:
        dest = package / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(unreal_probe.PACKAGE / relative, dest)
    binaries = package / "Binaries/Win64"
    binaries.mkdir(parents=True)
    module = "UnrealEditor-GreenwareSkinProbe.dll"
    (binaries / module).write_bytes(b"fixture for byte comparison only")
    manifest = {"BuildId": "test-editor", "Modules": {unreal_probe.NAME: module}}
    (binaries / "UnrealEditor.modules").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(unreal_probe, "PACKAGE", package)


def make_project(tmp_path):
    project = tmp_path / "Space in name" / "Game.uproject"
    project.parent.mkdir()
    project.write_text("{}", encoding="utf-8")
    return project


def editor(tmp_path, build_id):
    exe = tmp_path / "Engine" / "Binaries" / "Win64" / "UnrealEditor-Cmd.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    (exe.parent / "UnrealEditor.modules").write_text(json.dumps({"BuildId": build_id}))
    return exe


def test_install_reuses_the_exact_plugin_and_leaves_project_settings_alone(tmp_path):
    from greenware.unreal_probe import PACKAGE

    manifest = json.loads((PACKAGE / "Binaries/Win64/UnrealEditor.modules").read_bytes())
    project = make_project(tmp_path)
    exe = editor(tmp_path, manifest["BuildId"])
    plugin = install(project, exe)
    assert (plugin / "Source/GreenwareSkinProbe/Public/GreenwareSkinProbeLibrary.h").is_file()
    module = Path("Binaries/Win64") / manifest["Modules"]["GreenwareSkinProbe"]
    assert (plugin / module).read_bytes() == (PACKAGE / module).read_bytes()
    modified = (plugin / module).stat().st_mtime_ns
    assert install(project, exe) == plugin
    assert (plugin / module).stat().st_mtime_ns == modified
    assert project.read_bytes() == b"{}"


def test_refuses_an_editor_with_a_different_build_id_before_install(tmp_path):
    project = make_project(tmp_path)
    with pytest.raises(ValueError, match="build ID"):
        install(project, editor(tmp_path, "different-editor"))
    assert not (project.parent / "Plugins/GreenwareSkinProbe").exists()


def test_preserves_an_unrelated_project_plugin(tmp_path):
    from greenware.unreal_probe import PACKAGE

    project = make_project(tmp_path)
    plugin = project.parent / "Plugins/GreenwareSkinProbe"
    plugin.mkdir(parents=True)
    custom = plugin / "private.txt"
    custom.write_bytes(b"project contents")
    manifest = json.loads((PACKAGE / "Binaries/Win64/UnrealEditor.modules").read_bytes())
    with pytest.raises(ValueError, match="existing"):
        install(project, editor(tmp_path, manifest["BuildId"]))
    assert list(plugin.iterdir()) == [custom]
