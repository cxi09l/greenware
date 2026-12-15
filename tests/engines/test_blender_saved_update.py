"""Run Blender's registered file operators in disposable projects."""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess

import pytest

from greenware.matrix.engines import engine_path
from greenware.ops.build import build

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.blender]


def _blender(workspace, phase, *args):
    report = workspace / f"{phase}.json"
    script = ROOT / "tests" / "engines" / "blender_saved_update.py"
    cmd = [str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1",
           "--python", str(script), "--", str(ROOT / "importers"), str(report), phase, *map(str, args)]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    assert result.returncode == 0 and report.exists(), f"{phase}\n{result.stdout[-4000:]}\n{result.stderr[-4000:]}"
    return json.loads(report.read_text(encoding="utf-8"))


def _truncated(source, dest, *, mend_lengths):
    """Remove some of the last accessor, optionally correcting the GLB and BIN chunk lengths.

    Refresh the inventory too, so a digest check alone cannot pass this case.
    """
    shutil.copytree(source.parent, dest)
    document = json.loads(source.read_text(encoding="utf-8"))
    filename = document["levels"][0]["file"]
    glb = dest / filename
    data = bytearray(glb.read_bytes()[:-12])
    if mend_lengths:
        json_length, = struct.unpack_from("<I", data, 12)
        bin_header = 20 + json_length
        struct.pack_into("<I", data, 8, len(data))
        struct.pack_into("<I", data, bin_header, len(data) - bin_header - 8)
    glb.write_bytes(data)
    inventory = dest / (document["asset"] + ".files.json")
    contents = json.loads(inventory.read_text(encoding="utf-8"))
    contents["files"][filename] = hashlib.sha256(data).hexdigest()
    inventory.write_text(json.dumps(contents), encoding="utf-8")
    return dest / source.name


@pytest.mark.parametrize("failure", ["truncated", "short-bin", "after-mesh"])
def test_stock_import_cleans_every_datablock_and_can_retry(workspace, failure):
    revision = build(str(workspace / "programs/cabinet.gw.py"), out=str(workspace / "A"))
    sidecar = workspace / revision.bundle / "cabinet.gw.json"
    invalid = sidecar if failure == "after-mesh" else _truncated(sidecar, workspace / "B",
                                                                  mend_lengths=failure == "short-bin")
    seen = _blender(workspace, "stock", sidecar, invalid, failure)
    assert seen["refusal"], seen
    if failure == "after-mesh":
        assert seen["created_meshes"] == 2 and "injected" in seen["refusal"], seen
    assert seen["after"] == seen["before"], seen
    assert seen["retry"] == ["FINISHED"] and seen["assets"] == 1, seen


def test_a_failure_after_the_collision_objects_cleans_them_too(workspace):
    """M0-19: the crate's collision shapes are made last, in their own collection; a failure then leaves none."""
    revision = build(str(workspace / "programs/crate.gw.py"), out=str(workspace / "A"))
    sidecar = workspace / revision.bundle / "crate.gw.json"
    seen = _blender(workspace, "stock", sidecar, sidecar, "after-collision")
    assert seen["created_meshes"] == 3 and "injected" in seen["refusal"], seen
    assert seen["after"] == seen["before"], seen
    assert seen["retry"] == ["FINISHED"] and seen["assets"] == 1, seen


DRAWER_UNIT = '''from greenware import Asset, box, slide

PARAMS = {"width": 0.4, "socket_height": 0.05, "tagged": 0}


def build(p):
    unit = Asset("drawer_unit")
    values = {"gloss": 0.2, "mass": 0.7} if p.tagged else None
    body = unit.part(box(p.width, 0.3, 0.4), group="body", material="wood", values=values)
    drawer = unit.part(box(p.width / 2, 0.12, 0.08), group="drawer", material="metal", on=body,
                       at=(0.02, -0.1, 0.1), moves=slide("-y", travel=(0.0, 0.2)))
    unit.attach("grip", on=drawer, at=(0, -0.07, p.socket_height))
    return unit
'''


def test_new_value_set_refuses_a_saved_project_uv_map_with_the_same_name(workspace):
    program = workspace / "programs/drawer_unit.gw.py"
    program.write_text(DRAWER_UNIT, encoding="utf-8")
    first = build(str(program), out=str(workspace / "A"))
    tagged = build(str(program), params={"tagged": 1, "width": 0.8}, out=str(workspace / "C"))
    sidecar = workspace / tagged.bundle / "drawer_unit.gw.json"
    assert json.loads(sidecar.read_text(encoding="utf-8"))["values"]["mass"]["set"] == 2
    blend = workspace / "kitchen.blend"
    _blender(workspace, "place", blend, workspace / first.bundle / "drawer_unit.gw.json")
    plain = workspace / "plain.blend"
    shutil.copyfile(blend, plain)
    project = _blender(workspace, "add_project_uv", blend)["scene"]
    failed = _blender(workspace, "colliding_uv", blend, sidecar)
    assert "UV2" in failed["refusal"] and failed["same_ids"], failed
    assert failed["scene"] == failed["before"] == project
    assert _blender(workspace, "reopen", blend)["scene"] == project
    updated = _blender(workspace, "apply", plain, sidecar)["scene"]["placed"]
    assert updated["meshes"] == _blender(workspace, "clean", sidecar)


def test_selected_saved_instance_survives_failures_then_updates_twice(workspace):
    program = workspace / "programs/drawer_unit.gw.py"
    program.write_text(DRAWER_UNIT, encoding="utf-8")

    def revision(name, **params):
        result = build(str(program), params=params, out=str(workspace / name))
        return workspace / result.bundle / "drawer_unit.gw.json"

    first = revision("A")
    wider = revision("C", width=0.8)
    corrupt = _truncated(wider, workspace / "B", mend_lengths=True)
    shifted = revision("shifted", width=0.8, socket_height=0.15)
    program.write_text(DRAWER_UNIT.replace('unit.attach("grip"', 'unit.attach("handle"'), encoding="utf-8")
    renamed = revision("renamed", width=0.8, socket_height=0.15)
    blend = workspace / "kitchen.blend"
    original = _blender(workspace, "place", blend, first)["scene"]
    picked = original["placed"]
    assert picked["meshes"]["root"]["width"] == 0.4 and picked["meshes"]["drawer"]["width"] == 0.2
    assert picked["bindings"] == {"root": [["DATA", "Kitchen paint"]], "drawer": [["OBJECT", "Kitchen paint"]]}
    assert picked["paint_color"] == [0.12, 0.25, 0.6, 1]
    assert picked["attachment"][0] == picked["socket"] and picked["root_transform"][0] == [1.25, -0.5, 0.75]
    project = _blender(workspace, "project_data", blend, wider)
    for case, reason in (("mesh", "shared"), ("collection", "shared"), ("uv", "UV3"), ("attribute", "UV2")):
        assert reason in project[case]["refusal"] and project[case]["unchanged"], project[case]
    assert project["mesh_reference"] and project["collection_reference"] and project["uv_preserved"], project
    assert project["attribute_preserved"], project
    for phase, bundle in (("corrupt", corrupt), ("ambiguous", wider), ("incompatible", renamed), ("injected", wider)):
        failed = _blender(workspace, phase, blend, bundle)
        assert failed["before"] == original and failed["scene"] == original, (phase, failed)
        assert failed["refusal"] and failed["same_ids"], (phase, failed)
        if phase == "ambiguous":
            assert "selection" in failed["refusal"].lower(), failed
        if phase == "incompatible":
            assert "attachment" in failed["refusal"].lower(), failed
        if phase == "injected":
            assert "injected after writing" in failed["refusal"], failed
            assert sorted(failed["writes"]) == [[0.2, 0.4], [0.4, 0.8]], failed

    updated = _blender(workspace, "apply", blend, wider)
    assert updated["before"] == original and updated["same_ids"]
    changed = updated["scene"]
    assert updated["retry"] == changed
    assert changed["second"] == original["second"]
    new = changed["placed"]
    assert new["meshes"]["root"]["width"] == 0.8 and new["meshes"]["drawer"]["width"] == 0.4
    assert new["sidecar"] == json.loads(wider.read_text(encoding="utf-8"))
    assert {k: v for k, v in new.items() if k not in ("meshes", "sidecar")} == {
        k: v for k, v in picked.items() if k not in ("meshes", "sidecar")}
    for part in ("root", "drawer"):
        assert new["meshes"][part]["triangles"] == picked["meshes"][part]["triangles"] == 12
    assert new["meshes"] == _blender(workspace, "clean", wider)
    assert _blender(workspace, "reopen", blend)["scene"] == changed

    moved = _blender(workspace, "apply", blend, shifted)
    assert moved["same_ids"] and moved["retry"] == moved["scene"]
    assert moved["scene"]["second"] == original["second"]
    placed = moved["scene"]["placed"]
    assert placed["socket_matrix"][2][3] - new["socket_matrix"][2][3] == pytest.approx(0.10)
    for field in ("ids", "attachment", "socket_parent", "socket_metadata", "bindings", "root_transform"):
        assert placed[field] == new[field]
    socket_delta = [a - b for a, b in zip(placed["socket_world"], new["socket_world"], strict=True)]
    child_delta = [a - b for a, b in zip(placed["attachment_world"], new["attachment_world"], strict=True)]
    assert sum(value**2 for value in socket_delta) > 0.09**2
    assert child_delta == pytest.approx(socket_delta, abs=2e-5)
    assert _blender(workspace, "reopen", blend)["scene"] == moved["scene"]


def test_update_refuses_a_revision_whose_gameplay_data_differ(workspace):
    """M0-19: Update placed asset does not replace the collision objects or gameplay properties yet, so a revision
    whose gameplay section differs is refused and the placement is left as it was (a proposal, at M0's end)."""
    program = workspace / "programs/drawer_unit.gw.py"
    played_text = DRAWER_UNIT.replace("    return unit\n", "    unit.gameplay(mass_kg=3.0)\n    return unit\n")
    assert played_text != DRAWER_UNIT
    program.write_text(played_text, encoding="utf-8")
    plain = workspace / "plain/drawer_unit.gw.py"  # the file is named after its asset
    plain.parent.mkdir()
    plain.write_text(DRAWER_UNIT, encoding="utf-8")
    first = workspace / build(str(plain), out=str(workspace / "A")).bundle / "drawer_unit.gw.json"
    played = workspace / build(str(program), out=str(workspace / "B")).bundle / "drawer_unit.gw.json"
    assert json.loads(played.read_text(encoding="utf-8"))["gameplay"] == {"mass_kg": 3.0}
    blend = workspace / "kitchen.blend"
    original = _blender(workspace, "place", blend, first)["scene"]
    failed = _blender(workspace, "gameplay", blend, played)
    assert failed["before"] == original and failed["scene"] == original, failed
    assert "gameplay" in failed["refusal"] and failed["same_ids"], failed


def test_a_placed_crates_collision_moves_with_it_and_survives_updates(workspace):
    """M0-19: each collision object is a child of level 0's root, so it follows the placed crate. A revision with
    other gameplay data is refused and leaves the shapes as they were; the same revision updates and keeps them."""
    program = str(workspace / "programs/crate.gw.py")
    first = workspace / build(program, out=str(workspace / "A")).bundle / "crate.gw.json"
    heavier = workspace / build(program, params={"mass_kg": 13.0}, out=str(workspace / "B")).bundle / "crate.gw.json"
    blend = workspace / "storeroom.blend"
    placed = _blender(workspace, "crate_place", blend, first)
    assert placed["followed_off"] < 1e-6, placed
    shapes = placed["shapes"]
    assert sorted(shapes) == ["crate_collision_body", "crate_collision_handle", "crate_collision_lid"], placed
    assert all(s["parent"] == placed["root"] and s["collections"] == ["crate_collision"] for s in shapes.values())
    refused = _blender(workspace, "crate_update", blend, heavier)
    assert "gameplay" in refused["refusal"] and refused["same_ids"] and refused["shapes"] == shapes, refused
    again = _blender(workspace, "crate_update", blend, first)
    assert again["refusal"] == "" and again["same_ids"] and again["shapes"] == shapes, again
    assert _blender(workspace, "crate_reopen", blend)["shapes"] == shapes


FIGURE_BONES = ["foot_l", "hand_l", "head", "hips", "lower_arm_l", "shin_l", "spine", "thigh_l", "upper_arm_l"]


def test_saved_named_colliders_change_and_rollback_on_a_placed_asset(workspace):
    program = workspace / "programs/rail_pair.gw.py"
    program.write_text('''from greenware import Asset, box
PARAMS = {"width": .2, "second": 0}
def build(p):
    asset = Asset("rail_pair")
    deck = asset.part(box(2, 1, .3), group="deck", material="wood")
    asset.collider(box(2, p.width, .3), on=deck, name="left", at=(0, -.35, 0))
    if p.second:
        asset.collider(box(2, .1, .3), on=deck, name="right", at=(0, .35, 0))
    return asset
''', encoding="utf-8")
    first = workspace / build(str(program), out="A").bundle / "rail_pair.gw.json"
    revised = workspace / build(str(program), params={"width": .3, "second": 1}, out="B").bundle / "rail_pair.gw.json"
    blend = workspace / "rails.blend"
    original = _blender(workspace, "crate_place", blend, first)["shapes"]
    failed = _blender(workspace, "collider_rollback", blend, revised)
    assert "injected after native collider edits" in failed["refusal"] and failed["same_ids"]
    assert failed["shapes"] == original == _blender(workspace, "crate_reopen", blend)["shapes"]
    applied = _blender(workspace, "crate_update", blend, revised)
    assert not applied["refusal"], applied
    shapes = {s["data"]["name"]: s for s in applied["shapes"].values()}
    assert set(shapes) == {"left", "right"}
    assert shapes["left"]["world"] == next(iter(original.values()))["world"]
    for name, half in (("left", .15), ("right", .05)):
        assert shapes[name]["parent"] == next(iter(original.values()))["parent"]
        assert {abs(v[1]) for v in shapes[name]["local_vertices"]} == {half}
    assert _blender(workspace, "crate_reopen", blend)["shapes"] == applied["shapes"]
    retry = _blender(workspace, "crate_update", blend, revised)
    assert retry["same_ids"] and not retry["refusal"] and retry["shapes"] == applied["shapes"]


def test_a_failure_after_the_rig_cleans_the_armature_and_its_clip_too(workspace):
    """M0-20: the figure's armature, vertex groups and clip are made after its mesh; a failure then leaves none."""
    revision = build(str(workspace / "programs/figure.gw.py"), out=str(workspace / "A"))
    sidecar = workspace / revision.bundle / "figure.gw.json"
    seen = _blender(workspace, "stock", sidecar, sidecar, "after-rig")
    assert seen["created_meshes"] == 1 and "injected" in seen["refusal"], seen
    assert seen["after"] == seen["before"], seen
    assert seen["retry"] == ["FINISHED"] and seen["assets"] == 1, seen


def test_a_placed_figures_rig_follows_it_and_update_refuses_a_skinned_revision(workspace):
    """M0-20: the armature is a child of level 0's root, so it follows the placed figure; the mesh has one vertex
    group a bone and an Armature modifier; the test clip is the armature's action. Update placed asset does not
    update a skinned asset yet (a proposal, at M0's end): it refuses and changes nothing."""
    program = str(workspace / "programs/figure.gw.py")
    first = workspace / build(program, out=str(workspace / "A")).bundle / "figure.gw.json"
    taller = workspace / build(program, params={"height": 1.1}, out=str(workspace / "B")).bundle / "figure.gw.json"
    blend = workspace / "stage.blend"
    placed = _blender(workspace, "rig_place", blend, first)
    assert placed["rig"] == "figure_rig" and placed["rig_parent"] == placed["root"] == "figure", placed
    assert placed["followed_off"] < 1e-6, placed
    assert placed["groups"] == FIGURE_BONES and placed["modifiers"] == [["ARMATURE", "figure_rig"]], placed
    assert placed["action"] == "figure_test" and placed["clip"]["name"] == "test", placed
    refused = _blender(workspace, "rig_update", blend, taller)
    assert "skinned" in refused["refusal"] and refused["same_ids"], refused


M1_CRATE = '''import numpy as np
from greenware import Asset, box, hinge

PARAMS = {"width": 0.5, "roughness": 0.6}


def _checker(n: int = 32) -> np.ndarray:
    y, x = np.mgrid[0:n, 0:n]
    img = np.zeros((n, n, 4), dtype=np.uint8)
    img[(x >= n // 2) ^ (y >= n // 2)] = [210, 35, 35, 255]
    img[~((x >= n // 2) ^ (y >= n // 2))] = [35, 85, 210, 255]
    return img


def _mr(n: int = 32) -> np.ndarray:
    img = np.full((n, n, 4), [0, 180, 40, 255], dtype=np.uint8)
    return img


def build(p):
    a = Asset("m1_crate")
    a.material("crate", base_color=(1.0, 1.0, 1.0), base_map=_checker(), mr_map=_mr(), roughness=p.roughness, metallic=1.0)
    a.material("lid", base_color=(0.15, 0.55, 0.3), roughness=0.7)
    body = a.part(box(p.width, 0.4, 0.35), group="body", material="crate")
    a.part(box(p.width, 0.4, 0.05), group="lid", material="lid", on=body, at=(0, 0, 0.35),
           moves=hinge("x", (0, 90)), key="lid_hinge")
    return a
'''


def test_textured_import_rollback_and_saved_update_with_durable_key(workspace):
    """M1-04 + M1-05: a failed textured import cleans up packed bpy.data.images; a saved-scene geometry update
    on a textured asset with durable key= succeeds without leaking images; changing authored material properties
    refuses cleanly rather than leaving materials half-updated."""
    program = workspace / "programs/m1_crate.gw.py"
    program.write_text(M1_CRATE, encoding="utf-8")
    v1 = workspace / build(str(program), params={"width": 0.5, "roughness": 0.6},
                           out=str(workspace / "A")).bundle / "m1_crate.gw.json"
    v2 = workspace / build(str(program), params={"width": 0.8, "roughness": 0.6},
                           out=str(workspace / "B")).bundle / "m1_crate.gw.json"
    v3 = workspace / build(str(program), params={"width": 0.8, "roughness": 0.25},
                           out=str(workspace / "C")).bundle / "m1_crate.gw.json"

    # Rollback after mesh creation must clean up packed bpy.data.images as well as meshes/materials.
    rollback = _blender(workspace, "stock", v1, v1, "after-mesh")
    assert rollback["created_meshes"] == 2 and "injected" in rollback["refusal"], rollback
    assert rollback["after"] == rollback["before"], rollback
    assert rollback["retry"] == ["FINISHED"] and rollback["assets"] == 1, rollback

    blend = workspace / "m1.blend"
    placed = _blender(workspace, "m1_place", blend, v1)
    assert placed["root_width"] == 0.5 and placed["lid_width"] == 0.5, placed
    assert placed["lid_node"] == "lid_hinge", placed
    assert len(placed["packed_images"]) == 2, placed

    # Geometry-only update preserves native IDs, durable key node, and packed images without leaking staging images.
    updated = _blender(workspace, "m1_update", blend, v2)
    assert updated["refusal"] == "" and updated["same_ids"], updated
    assert updated["scene"]["root_width"] == 0.8 and updated["scene"]["lid_width"] == 0.8, updated
    assert updated["scene"]["lid_node"] == "lid_hinge", updated
    assert updated["scene"]["packed_images"] == placed["packed_images"], updated
    assert _blender(workspace, "m1_reopen", blend) == updated["scene"]

    # Authored material edit is refused accurately without leaking staging images or mutating the saved scene.
    refused = _blender(workspace, "m1_update", blend, v3)
    assert "authored material" in refused["refusal"] and refused["same_ids"], refused
    assert refused["scene"] == updated["scene"]
    assert _blender(workspace, "m1_reopen", blend) == updated["scene"]
