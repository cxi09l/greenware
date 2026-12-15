"""Public headless updates preserve the source placement and reopen the published copy."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

import pytest

from engines.test_blender_saved_update import DRAWER_UNIT, _blender
from greenware import GreenwareError, build, update
from greenware.matrix.engines import engine_path
from greenware.matrix.run import UPROJECT

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.cold_editors]


@pytest.mark.blender
def test_blender_updates_only_selected_placement_in_new_file(workspace):
    program = workspace / "programs/drawer_unit.gw.py"
    program.write_text(DRAWER_UNIT, encoding="utf-8")
    original = build(str(program), out="A")
    wider = build(str(program), params={"width": .8}, out="B")
    source = workspace / "placed.blend"
    before = _blender(workspace, "place", source, Path(original.bundle).resolve() / "drawer_unit.gw.json")["scene"]
    digest = sha256(source.read_bytes()).hexdigest()
    with pytest.raises(GreenwareError, match="2 matching Blender placements"):
        update(bundle=wider.bundle, scene=str(source), engine="blender", out="ambiguous")
    assert not Path("ambiguous").exists()
    label = before["placed"]["ids"][0][0]
    result = update(bundle=wider.bundle, scene=str(source), engine="blender", placement=label, out="revised")
    assert result.reopened and result.fingerprint == wider.fingerprint
    after = _blender(workspace, "reopen", Path(result.scene).resolve())["scene"]
    assert after["second"] == before["second"]
    placed = after["placed"]
    assert placed["meshes"]["root"]["width"] == pytest.approx(.8)
    for field in ("ids", "root_transform", "bindings", "attachment", "socket_parent"):
        assert placed[field] == before["placed"][field]
    from helpers.three_ways import cli, mcp

    for name, call in (("cli", cli), ("mcp", mcp)):
        response = call("update", bundle=wider.bundle, scene=str(source), engine="blender", placement=label,
                        out=f"revised-{name}")
        assert response["reopened"] and response["fingerprint"] == result.fingerprint
        assert response["placement"] == label and Path(response["scene"]).is_file()
    assert sha256(source.read_bytes()).hexdigest() == digest


@pytest.mark.unreal
def test_unreal_updates_shared_asset_in_project_copy(workspace):
    exe = engine_path("unreal")
    project = workspace / "source/SceneGate.uproject"
    project.parent.mkdir()
    (project.parent / "Content").mkdir()
    project.write_text(json.dumps(UPROJECT), encoding="utf-8")
    program = workspace / "programs/box.gw.py"
    bundles = {k: str(Path(build(str(program), params={"width": width}, out=k).bundle).resolve())
               for k, width in (("A", .4), ("C", .85))}
    script = ROOT / "tests/engines/unreal_saved_scene.py"

    def observe(scene, phase):
        output = workspace / (phase + ".json")
        cmd = [str(exe), str(scene), f"-ExecutePythonScript={script}", "-RenderOffScreen",
               "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"]
        run = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=900,
                             env={**os.environ, "GREENWARE_SCENE_GATE": json.dumps(
                                 {"phase": phase, "bundles": bundles, "output": str(output)})})
        assert run.returncode == 0 and output.exists(), run.stdout[-2500:]
        result = json.loads(output.read_bytes())
        assert "error" not in result, result
        return result["scene"]

    initial = observe(project, "place_A")

    def inventory():
        return {p.relative_to(project.parent).as_posix(): sha256(p.read_bytes()).hexdigest()
                for p in (project.parent / "Content").rglob("*") if p.is_file()}

    source_files = inventory()
    result = update(bundle=bundles["C"], scene=str(project), engine="unreal", out="revised",
                    map_path="/Game/SceneGate/Placed", placement="Placed greenware box")
    assert inventory() == source_files
    assert result.changes["shared_asset"] == "/Game/Greenware/Assets/box/box"
    assert result.changes["shared_asset"] in result.text()
    revised = observe(Path(result.scene).resolve(), "reopen_C")
    assert revised["size_cm"] == pytest.approx([85, 30, 20])
    assert {k: v for k, v in revised.items() if k != "size_cm"} == {
        k: v for k, v in initial.items() if k != "size_cm"}
