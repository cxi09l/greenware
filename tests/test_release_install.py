"""Local delivery of the platform-independent kit and the helper files used in a project."""
from base64 import b64decode
from hashlib import sha512
from io import BytesIO, TextIOWrapper
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

import greenware
from greenware.levels import meshopt
from greenware import unreal_probe as probe
from helpers.three_ways import three_ways
from scripts import build_wheels, check_native

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("omitted", [
    "importers/greenware-unreal/greenware_unreal/actions.py",
    "importers/greenware-godot/addons/greenware/plugin.cfg",
    "node_modules/three/LICENSE",
    "node_modules/three/examples/jsm/libs/meshopt_decoder.module.js",
])
def test_resource_snapshot_must_include_every_required_file(omitted):
    packed = BytesIO()
    with ZipFile(ROOT / "src/greenware/engine-resources.zip") as source, ZipFile(packed, "w") as subset:
        assert omitted in source.namelist()
        for name in source.namelist():
            if name != omitted:
                subset.writestr(name, source.read(name))
    lock = json.loads((ROOT / "package-lock.json").read_bytes())["packages"]
    with pytest.raises(RuntimeError, match="missing") as caught:
        check_native._verify_helpers(packed.getvalue(), lock)
    assert omitted in str(caught.value)


@pytest.mark.parametrize("folder", ["Binaries", "Intermediate", "Saved", "DerivedDataCache"])
def test_private_engine_cache_files_are_rejected(folder):
    with pytest.raises(RuntimeError, match="Unwanted"):
        check_native._check_delivery([f"greenware/unreal_probe/GreenwareSkinProbe/{folder}/log.txt"])


def test_wheel_builder_can_forward_utf8_progress_to_a_legacy_console(monkeypatch):
    capture = BytesIO()
    stream = TextIOWrapper(capture, encoding="cp1252")
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", stream)
        check_native.run("build", [sys.executable, "-c", "import sys; sys.stdout.buffer.write('built ✓'.encode())"])
    assert b"built \\u2713" in capture.getvalue()


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16-le"])
def test_local_compiler_paths_are_remapped_and_identified_without_printing_them(tmp_path, monkeypatch, encoding):
    cargo = tmp_path / "builder with spaces" / "cargo"
    monkeypatch.setenv("CARGO_HOME", str(cargo))
    monkeypatch.setenv("CARGO_ENCODED_RUSTFLAGS", "-C\x1fopt-level=2")
    flags = check_native._native_build_env()["CARGO_ENCODED_RUSTFLAGS"].split("\x1f")
    assert flags[:2] == ["-C", "opt-level=2"]
    assert f"--remap-path-prefix={cargo}=/build/cargo" in flags
    file = BytesIO()
    with ZipFile(file, "w") as archive:
        archive.writestr("greenware/_native_core.pyd", str(cargo / "registry/dependency.rs").encode(encoding))
    with ZipFile(file) as archive, pytest.raises(RuntimeError, match="local cargo path") as caught:
        check_native._check_paths(archive)
    assert "builder with spaces" not in str(caught.value)


def test_plain_kit_without_rust_has_scripts_skills_and_sources(tmp_path, monkeypatch):
    monkeypatch.setenv("UV_OFFLINE", "1")
    monkeypatch.setenv("RUSTUP_TOOLCHAIN", "greenware-no-toolchain")
    out = tmp_path / "local wheels"
    build_wheels.prepare(out, python_only=True)
    wheel, = out.iterdir()
    assert wheel.name.endswith("-py3-none-any.whl")
    with ZipFile(wheel) as package:
        names = package.namelist()
        assert not any("/Binaries/" in name or name.endswith((".pyd", ".dll", ".so")) for name in names)
        assert sum(name.endswith("/SKILL.md") for name in names) == 7
        assert "greenware/engine-resources.zip" in names
        for path in probe.SOURCE:
            entry = f"greenware/unreal_probe/{probe.NAME}/{path.as_posix()}"
            assert package.read(entry) == (probe.PACKAGE / path).read_bytes()
        assert package.read(f"greenware/levels/{meshopt.PACKAGED.name}") == meshopt.PACKAGED.read_bytes()
    with pytest.raises(SystemExit, match="fresh directory"):
        build_wheels.prepare(out, python_only=True)
    monkeypatch.setattr(build_wheels, "ROOT", tmp_path)
    with pytest.raises(SystemExit, match="outside dist"):
        build_wheels.prepare(tmp_path / "dist" / "blocked", python_only=True)


def test_project_helpers_across_interfaces_and_conflicts_before_writing(workspace):
    default = three_ways("importers", out="helpers")
    assert set(default) == {"blender", "unreal"}
    assert not Path("helpers/greenware-unity").exists()
    result = three_ways("importers", out="helpers", all_helpers=True)
    assert {k: result[k] for k in default} == default
    with ZipFile(result["blender"]) as package:
        assert "greenware_blender/__init__.py" in package.namelist()
    for target, files in {
        "unreal": ("importer.py", "greenware_glb.py"),
        "godot": ("plugin.cfg", "plugin.gd", "greenware_bundle.gd", "greenware_roles.gd"),
        "unity": ("package.json", "Runtime/GreenwareMaterials.cs", "Editor.meta"),
        "three": ("package.json", "index.js", "embedded.js", "behaviours.js"),
        "roblox": ("capture.py", "capture.luau", "planar-probe.luau"),
        "unreal_probe": probe.SOURCE,
    }.items():
        for name in files:
            assert (Path(result[target]) / name).is_file()
    assert not list(Path("helpers").rglob("Binaries"))
    assert not list(Path("helpers").rglob("__pycache__"))
    assert not (Path(result["roblox"]) / "verify.py").exists()  # requires a checkout fixture
    local = Path(result["unity"]) / "Runtime/GreenwareMaterials.cs"
    local.write_text("project edit", encoding="utf8")
    Path(result["blender"]).unlink()
    assert three_ways("importers", out="helpers", all_helpers=True)["error"]["code"] == "IMPORTER_CONFLICT"
    assert local.read_text(encoding="utf8") == "project edit"
    assert not Path(result["blender"]).exists()
    assert three_ways("importers", out="helpers") == default
    assert local.read_text(encoding="utf8") == "project edit"
    local.unlink()
    assert three_ways("importers", out="helpers", all_helpers=True) == result
    assert local.stat().st_size > 0


def test_sbox_workspace_can_request_helpers_but_cannot_mix_destinations(workspace, monkeypatch):
    greenware.init(path="sbox-only", targets=["sbox"])
    monkeypatch.chdir("sbox-only")
    assert set(three_ways("importers", out="addons")) == {"blender", "unreal"}
    assert set(three_ways("importers", out="addons", all_helpers=True)) == {
        "blender", "unreal", "unreal_probe", "godot", "unity", "three", "roblox"
    }
    refused = three_ways("importers", out="Assets", sbox="out/bench", all_helpers=True)
    assert refused["error"]["code"] == "BAD_ARGUMENT"
    assert not Path("Assets").exists()


def test_checkout_override_cannot_leak_extra_files_or_export_an_incomplete_addon(tmp_path, monkeypatch):
    with ZipFile(ROOT / "src/greenware/engine-resources.zip") as package:
        package.extractall(tmp_path)
    source = tmp_path / "importers"
    monkeypatch.setenv("GREENWARE_IMPORTERS", str(source))
    (source / "greenware-unity/notes.txt").write_text("local notes")
    result = greenware.importers(out=str(tmp_path / "delivered"), all_helpers=True)
    assert not (Path(result.unity) / "notes.txt").exists()
    with pytest.raises(greenware.GreenwareError, match="overlaps"):
        greenware.importers(out=str(source / "output"))
    (source / "greenware-godot/addons/greenware/plugin.cfg").unlink()
    with pytest.raises(greenware.GreenwareError) as error:
        greenware.importers(out=str(tmp_path / "incomplete"), all_helpers=True)
    assert error.value.code == "NO_IMPORTERS"
    assert not (tmp_path / "incomplete/greenware-blender.zip").exists()
    assert Path(greenware.importers(out=str(tmp_path / "default")).blender).is_file()


def test_checked_optimizer_needs_no_npm_cache_and_rejects_bad_override(tmp_path, monkeypatch):
    for name in (meshopt.ENV, "npm_config_cache", "NPM_CONFIG_CACHE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    archive = meshopt.archive()
    assert archive == meshopt.PACKAGED
    lock = json.loads((ROOT / "package-lock.json").read_bytes())["packages"]["node_modules/meshoptimizer"]
    assert archive.name == f"meshoptimizer-{lock['version']}.tgz"
    assert sha512(archive.read_bytes()).digest() == b64decode(lock["integrity"].removeprefix("sha512-"))
    with tarfile.open(archive) as package:
        assert b"MIT License" in package.extractfile("package/LICENSE.md").read()
    assert set(meshopt.modules(archive, ("encoder", "simplifier", "decoder"))) == {"encoder", "simplifier", "decoder"}
    other = tmp_path / "unverified.tgz"
    other.write_bytes(b"not a reviewed archive")
    monkeypatch.setenv(meshopt.ENV, str(other))
    with pytest.raises(greenware.GreenwareError, match="digest"):
        meshopt.modules(meshopt.archive(), ("decoder",))
    monkeypatch.setenv("PATH", "")
    with pytest.raises(greenware.GreenwareError, match="needs Node"):
        meshopt._node()


def test_installed_sources_accept_only_a_matching_local_probe(tmp_path, monkeypatch):
    source = tmp_path / "source"
    for path in probe.SOURCE:
        (source / path.parent).mkdir(parents=True, exist_ok=True)
        (source / path).write_bytes((probe.PACKAGE / path).read_bytes())
    monkeypatch.setattr(probe, "PACKAGE", source)
    monkeypatch.delenv(probe.BUILT, raising=False)
    project = tmp_path / "Game.uproject"
    project.write_text("{}")
    editor = tmp_path / "Engine/Binaries/Win64/UnrealEditor-Cmd.exe"
    editor.parent.mkdir(parents=True)
    editor.touch()
    (editor.parent / "UnrealEditor.modules").write_text('{"BuildId":"local"}')
    with pytest.raises(ValueError, match="--all-helpers.*" + probe.BUILT):
        probe.install(project, editor)
    assert not (tmp_path / "Plugins").exists()
    built = tmp_path / "built"
    binaries = built / "Binaries/Win64"
    binaries.mkdir(parents=True)
    manifest = binaries / "UnrealEditor.modules"
    module = {"BuildId": "other", "Modules": {probe.NAME: "test-module"}}
    manifest.write_text(json.dumps(module))
    monkeypatch.setenv(probe.BUILT, str(built))
    with pytest.raises(ValueError, match="build ID"):
        probe.install(project, editor)
    module["BuildId"] = "local"
    manifest.write_text(json.dumps(module))
    with pytest.raises(ValueError, match="No skin probe module"):
        probe.install(project, editor)
    (binaries / "test-module").write_text("compiled fixture")
    plugin = probe.install(project, editor)
    assert (plugin / "Binaries/Win64/test-module").read_text() == "compiled fixture"
    assert probe.install(project, editor, built) == plugin
    (plugin / "Binaries/Win64/test-module").write_text("user's edit")
    with pytest.raises(ValueError, match="existing"):
        probe.install(project, editor)
    assert (plugin / "Binaries/Win64/test-module").read_text() == "user's edit"
