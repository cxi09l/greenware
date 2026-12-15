"""A saved native placement refuses with the same names reported by check."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

import pytest

from engines.common import keep
from greenware import GreenwareError, build, check, update
from greenware.bundle.name_contract import describe_name_change
from greenware.matrix.engines import engine_path
from greenware.matrix.run import UPROJECT
from test_name_contract import CHANGES, make_revisions


ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.engine

BLENDER_PLACE = """
import os
import sys
import bpy

sys.path.insert(0, os.environ["GW_NAME_CONTRACT_ADAPTER"])
from greenware_blender.transaction import import_bundle
import_bundle(os.environ["GW_NAME_CONTRACT_BUNDLE"])
bpy.ops.wm.save_as_mainfile(filepath=os.environ["GW_NAME_CONTRACT_SCENE"])
"""

UNREAL_PLACE = """
import os
import sys
import unreal

sys.path.insert(0, os.environ["GW_NAME_CONTRACT_ADAPTER"])
from greenware_unreal.greenware_name_contract import UNREAL_TAG
from greenware_unreal.importer import import_bundle
levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
assert levels.new_level("/Game/Contract/Placed")
asset, _ = import_bundle(os.environ["GW_NAME_CONTRACT_BUNDLE"])
if os.environ["GW_NAME_CONTRACT_LEGACY"] == "1":
    unreal.EditorAssetLibrary.remove_metadata_tag(asset, UNREAL_TAG)
    assert unreal.EditorAssetLibrary.save_loaded_asset(asset, only_if_is_dirty=False)
if isinstance(asset, unreal.Blueprint):
    actor = actors.spawn_actor_from_class(asset.generated_class(), unreal.Vector(10, 20, 30))
else:
    actor = actors.spawn_actor_from_object(asset, unreal.Vector(10, 20, 30))
actor.set_actor_label("Contract placement")
assert levels.save_current_level()
"""


def _place(workspace, earlier, engine, *, legacy=False):
    executable = str(engine_path(engine))
    script = workspace / "place_contract.py"
    if engine == "blender":
        scene = workspace / "placed.blend"
        script.write_text(BLENDER_PLACE, encoding="utf-8")
        command = [executable, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(script)]
        package = scene
    else:
        scene = workspace / "unreal/Contract.uproject"
        (scene.parent / "Content").mkdir(parents=True)
        scene.write_text(json.dumps(UPROJECT), encoding="utf-8")
        script.write_text(UNREAL_PLACE, encoding="utf-8")
        command = [executable, str(scene), f"-ExecutePythonScript={script}", "-unattended", "-nop4",
                   "-nosplash", "-RenderOffScreen", "-stdout", "-FullStdOutLogOutput"]
        package = scene.parent / "Content/Contract/Placed.umap"
    proc = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=900,
                          env={**os.environ, "GW_NAME_CONTRACT_ADAPTER": str(ROOT / "importers" / f"greenware-{engine}"),
                               "GW_NAME_CONTRACT_BUNDLE": str(Path(earlier).resolve()),
                               "GW_NAME_CONTRACT_SCENE": str(scene),
                               "GW_NAME_CONTRACT_LEGACY": "1" if legacy else "0"})
    assert proc.returncode == 0 and package.is_file(), proc.stdout[-5000:] + proc.stderr[-1000:]
    return scene, package


@pytest.mark.parametrize("engine", [pytest.param("blender", marks=pytest.mark.blender),
                                   pytest.param("unreal", marks=pytest.mark.unreal)])
def test_placed_refusal_names_the_same_changes_as_check(workspace, monkeypatch, engine):
    monkeypatch.setenv("GREENWARE_IMPORTERS", str(ROOT / "importers"))
    earlier, proposed = make_revisions(workspace)
    report = check(proposed, against=earlier).model_dump(mode="json")
    assert report["ok"] and report["name_changes"] == CHANGES
    scene, package = _place(workspace, earlier, engine)
    before = sha256(package.read_bytes()).hexdigest()
    args = {"map_path": "/Game/Contract/Placed", "placement": "Contract placement"} if engine == "unreal" else {}
    with pytest.raises(GreenwareError) as exc:
        update(bundle=proposed, scene=str(scene), engine=engine, out="refused", **args)
    name_lines = [describe_name_change(change) for change in report["name_changes"]]
    assert all(line in exc.value.message for line in name_lines), exc.value.message
    assert not Path("refused").exists()
    assert sha256(package.read_bytes()).hexdigest() == before
    keep("M1-43", {f"{engine}.names.json": {"names": report["name_changes"], "refusal": exc.value.message}})


@pytest.mark.unreal
def test_legacy_unreal_checks_its_native_names_and_can_use_the_original_bundle(workspace, monkeypatch):
    monkeypatch.setenv("GREENWARE_IMPORTERS", str(ROOT / "importers"))
    earlier, proposed = make_revisions(workspace)
    scene, package = _place(workspace, earlier, "unreal", legacy=True)
    before = sha256(package.read_bytes()).hexdigest()
    args = dict(bundle=proposed, scene=str(scene), engine="unreal", map_path="/Game/Contract/Placed")
    with pytest.raises(GreenwareError) as native:
        update(out="refused-native", **args)
    native_refusal = native.value.message
    for name in ("attachment point 'peg' removed", "joint 'flap' removed", "material role 'metal' removed"):
        assert name in native_refusal, native_refusal
    assert not Path("refused-native").exists()

    original = Path(earlier) / "name_contract.gw.json"
    with pytest.raises(GreenwareError) as matched:
        update(out="refused-with-original", original=str(original), **args)
    full_refusal = matched.value.message
    assert all(describe_name_change(change) in full_refusal for change in CHANGES), full_refusal
    assert not Path("refused-with-original").exists()

    program = workspace / "programs/name_contract.gw.py"
    source = program.read_text(encoding="utf-8")
    extra = "    asset.collider(box(.08, .06, .04), on=body, name='uninstalled')\n"
    program.write_text(source.replace("    return asset\n", extra + "    return asset\n"), encoding="utf-8")
    wrong = build(str(program), out="wrong-original")
    with pytest.raises(GreenwareError, match="original bundle's collider names differ"):
        update(out="refused-collider-mismatch", original=wrong.bundle, **args)
    assert not Path("refused-collider-mismatch").exists()
    assert sha256(package.read_bytes()).hexdigest() == before
    keep("M1-43", {"unreal.legacy-names.json": {"native": native_refusal, "verified_original": full_refusal}})


@pytest.mark.unreal
def test_a_legacy_unreal_box_can_update_without_an_original_and_rejects_the_wrong_geometry(workspace, monkeypatch):
    monkeypatch.setenv("GREENWARE_IMPORTERS", str(ROOT / "importers"))
    program = "programs/box.gw.py"
    earlier = build(program, out="earlier")
    proposed = build(program, params={"width": .65}, out="proposed")
    wrong = build(program, params={"width": .31}, out="wrong")
    scene, package = _place(workspace, earlier.bundle, "unreal", legacy=True)
    before = sha256(package.read_bytes()).hexdigest()
    args = dict(bundle=proposed.bundle, scene=str(scene), engine="unreal", map_path="/Game/Contract/Placed")
    with pytest.raises(GreenwareError, match="original bundle's geometry or material bindings differ"):
        update(out="refused-mismatch", original=wrong.bundle, **args)
    assert not Path("refused-mismatch").exists()
    result = update(out="revised-box", **args)
    assert result.reopened and result.fingerprint == proposed.fingerprint
    assert sha256(package.read_bytes()).hexdigest() == before
    keep("M1-43", {"unreal.legacy-box.json": {"retained_source_sha256": before, "reopened": result.reopened,
                                            "revised_fingerprint": result.fingerprint}})
