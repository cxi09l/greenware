"""The installed wheel exports the editor packages in a workspace without a checkout."""
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

from helpers.three_ways import three_ways


ROOT = Path(__file__).resolve().parents[1]


def test_export_both_editor_packages_and_preserve_conflicts(workspace):
    exported = three_ways("importers", out="editors")
    with ZipFile(exported["blender"]) as addon:
        assert "greenware_blender/__init__.py" in addon.namelist()
        assert "greenware_blender/update.py" in addon.namelist()
    module = Path(exported["unreal"]) / "importer.py"
    assert "def import_bundle" in module.read_text(encoding="utf-8")
    module.write_text("artist file", encoding="utf-8")
    refusal = three_ways("importers", out="editors")
    assert refusal["error"]["code"] == "IMPORTER_CONFLICT"
    assert module.read_text(encoding="utf-8") == "artist file"


def test_installed_wheel_bad_override_then_recovery(tmp_path):
    # Run Python in isolated mode from outside the repo. Use the installed test
    # interpreter for dependencies and install this exact wheel into a fresh target.
    built = tmp_path / "built"
    target = tmp_path / "installed"
    subprocess.run(["uv", "build", "--offline", "--wheel", "--out-dir", str(built)],
                   cwd=ROOT, check=True, capture_output=True)
    wheel, = built.glob("*.whl")
    subprocess.run(["uv", "pip", "install", "--offline", "--python", sys.executable,
                    "--no-deps", "--target", str(target), str(wheel)], cwd=tmp_path, check=True, capture_output=True)
    script = """
import json, os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import greenware
from greenware.matrix.engines import importers_root
assert Path(greenware.__file__).resolve().is_relative_to(Path(sys.argv[1]).resolve())
try:
    importers_root()
except greenware.GreenwareError as exc:
    assert exc.code == 'NO_IMPORTERS' and 'unset' in exc.next
else:
    raise AssertionError('accepted invalid override')
del os.environ['GREENWARE_IMPORTERS']
adapters = importers_root()
for name in ['greenware-blender', 'greenware-unreal', 'greenware-godot', 'greenware-unity', 'greenware-three']:
    assert (adapters / name).is_dir(), name
assert (adapters.parent / 'node_modules/three/LICENSE').is_file()
print(json.dumps(greenware.importers(out='editors').model_dump()))
"""
    process = subprocess.run([sys.executable, "-I", "-c", script, str(target)], cwd=tmp_path,
                             env={**os.environ, "GREENWARE_IMPORTERS": str(tmp_path / "missing")},
                             text=True, capture_output=True)
    assert process.returncode == 0, process.stderr
    result = json.loads(process.stdout)
    assert (tmp_path / result["blender"]).is_file()
    assert (tmp_path / result["unreal"] / "importer.py").is_file()


def test_runbook_comes_from_editor_commands():
    from greenware import discover
    from greenware.matrix.placed import editor_arguments
    from greenware.matrix.run import TIMEOUTS

    entry, = discover(ids=["api:update"]).entries
    for engine, runbook in entry["contract"]["engine"].items():
        assert runbook["arguments"] == editor_arguments(engine, "<copied.uproject>", "<update_placed.py>")
        assert runbook["timeout_seconds_per_process"] == TIMEOUTS[engine]


def test_wheel_adapter_sources_match_the_checkout():
    root = ROOT / "importers"
    lock = json.loads((ROOT / "package-lock.json").read_bytes())["packages"]["node_modules/three"]
    with ZipFile(ROOT / "src/greenware/engine-resources.zip") as archive:
        adapters = {name for name in archive.namelist() if name.startswith("importers/")}
        # Git metadata is absent in a source archive. Compare the actual valid source tree in either setting.
        sources = {path.relative_to(ROOT).as_posix(): path for path in root.rglob("*")
                   if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"}
        assert adapters == set(sources)
        for name, path in sources.items():
            raw = path.read_bytes()
            assert archive.read(name) == raw or archive.read(name) == raw.replace(b"\r\n", b"\n"), name
        assert json.loads(archive.read("node_modules/three/package.json"))["version"] == lock["version"]
