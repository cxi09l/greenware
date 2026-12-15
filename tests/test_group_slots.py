"""M1-37: group slots keep geometry and roles while changing the primitive batches."""
from itertools import count
import hashlib
import json
from pathlib import Path
from shutil import copytree

import numpy as np
import pytest
from greenware.bundle.read import read_bundle
from greenware.measure.surface import read_surfaces
from greenware.ops.build import build_bundle
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways
from test_source_edit import _each_way, _mark


BRIDGE = """from PIL import Image

from greenware import Asset, box, drop


def build(p):
    a = Asset("footbridge")
    a.material("paint", base_map=Image.new("RGBA", (2, 2), (170, 60, 30, 255)), roughness=0.68)
    a.part(box(2, .8, .1), group="deck", material="wood")
    a.part(box(2, .06, .16), group="rails", material="wood", at=(0, .4, .35))
    a.part(box(2, .06, .16), group="rails", material="wood", at=(0, -.4, .35))
    a.part(box(.08, .08, .4), group="posts_TwoSided", material="paint", at=(.9, .4, .22))
    a.part(box(.08, .08, .4), group="posts_TwoSided", material="paint", at=(-.9, -.4, .22))
    a.part(box(.1, .8, .06), group="trim-paint", material="paint", at=(.8, 0, .09))
    a.levels(count=2, posts_TwoSided=drop(from_level=1))
    return a
"""


@pytest.fixture
def bridge(workspace):
    path = workspace / "footbridge.gw.py"
    path.write_text(BRIDGE, encoding="utf-8")
    _mark(workspace)
    return path


def _document_materials(doc):
    return {item["name"]: item for item in doc["materials"]}


def test_group_slots_are_stable_on_one_object_across_build_check_and_edit_routes(bridge):
    original = sdk("build", program=bridge.name, out="original")
    grouped = three_ways("build", program=bridge.name, merge="group")
    assert "error" not in grouped and "error" not in original, (grouped, original)
    assert grouped["source"] == original["source"]
    assert grouped["recipe_id"] != original["recipe_id"]
    assert grouped["fingerprint"] != original["fingerprint"]
    assert [(row["draw_calls"], row["draw_calls_added"]) for row in grouped["levels"]] == [(4, 2), (3, 1)]
    assert [row["draw_calls"] for row in original["levels"]] == [2, 2]
    assert all("draw_calls_added" not in row for row in original["levels"])
    assert [row["triangles"] for row in grouped["levels"]] == [72, 48]

    default, group = (read_bundle(Path(report["bundle"])) for report in (original, grouped))
    assert "merge" not in default.sidecar and group.sidecar["merge"] == "group"
    assert {name: props["role"] for name, props in group.sidecar["materials"].items()} == {
        "deck": "wood", "rails": "wood", "posts_TwoSided": "paint", "trim-paint": "paint",
    }
    assert [(part["group"], part["slot"], part["material"]) for part in group.sidecar["parts"]] == [
        ("deck", "deck", "wood"), ("rails", "rails", "wood"), ("rails", "rails", "wood"),
        ("posts_TwoSided", "posts_TwoSided", "paint"), ("posts_TwoSided", "posts_TwoSided", "paint"),
        ("trim-paint", "trim-paint", "paint"),
    ]
    assert json.loads((group.path / "footbridge.recipe.json").read_bytes())["merge"] == "group"
    record = PartsRecord.model_validate_json((group.path / "footbridge.parts.json").read_bytes())
    for lev, names in enumerate([["deck", "rails", "posts_TwoSided", "trim-paint"], ["deck", "rails", "trim-paint"]]):
        doc, _ = group.levels[lev]
        assert doc["nodes"] == [{"name": "footbridge", "mesh": 0}]
        assert len(doc["meshes"]) == 1
        gl_mats = _document_materials(doc)
        default_mats = _document_materials(default.levels[lev][0])
        assert list(gl_mats) == names
        assert len(doc["images"]) == len(doc["textures"]) == 1
        for name in names:
            role = group.sidecar["materials"][name]["role"]
            assert gl_mats[name] == {**default_mats[role], "name": name,
                                     "extras": {"greenware_role": role}}

        before = read_surfaces(default, lev, record.parts)[0]
        after = read_surfaces(group, lev, record.parts)[0]
        assert before.keys() == after.keys()
        for part_id in before:
            np.testing.assert_array_equal(before[part_id].faces, after[part_id].faces)

    checked = three_ways("check", bundle=grouped["bundle"], require_same_recipe=True)
    assert checked["ok"] and checked["rebuilt"] == grouped["fingerprint"]
    assert checked["recipe_recorded"] == checked["recipe_rebuilt"] == grouped["recipe_id"]

    source = bridge.read_bytes()
    # Each route edits its own copy of the existing bundle, so each can prove its association by base source ID.
    saved = Path(grouped["bundle"])
    initial = saved.rename("prior")
    previous = count()

    def restore():
        bridge.write_bytes(source)
        if saved.exists():
            saved.rename(f"previous-{next(previous)}")
        copytree(initial, saved)

    change = [{"old": ".06, .16", "new": ".07, .16", "all": True}]
    edited = _each_way("edit", restore, program=bridge.name, base=grouped["source"], replacements=change)
    assert edited["levels"][0]["draw_calls_added"] == 2
    assert "rails" in read_bundle(Path(edited["bundle"])).sidecar["materials"]

    converted = sdk("edit", program=bridge.name, base=edited["source"],
                    replacements=[{"old": ".07, .16", "new": ".08, .16", "all": True}], merge="material")
    assert "draw_calls_added" not in converted["levels"][0]
    assert "merge" not in read_bundle(Path(converted["bundle"])).sidecar

    copytree(initial, Path("unrelated") / bridge.name.removesuffix(".gw.py"))
    unrelated = sdk("edit", program=bridge.name, base=converted["source"], out="unrelated",
                    replacements=[{"old": ".08, .16", "new": ".09, .16", "all": True}])
    assert "draw_calls_added" not in unrelated["levels"][0]
    assert "merge" not in read_bundle(Path(unrelated["bundle"])).sidecar


@pytest.mark.parametrize(("change", "message", "step"), [
    ('group="rails", material="bronze"', "group 'rails' uses several material roles: bronze, wood", "each role"),
    ('group="RAILS", material="wood"', "'rails' and 'RAILS' differ only by letter case", "rename one group"),
])
def test_group_conflict_is_actionable_on_every_route_and_keeps_the_existing_bundle(bridge, change, message, step):
    default = sdk("build", program=bridge.name)
    path = Path(default["bundle"]) / "footbridge.glb"
    before = path.read_bytes()
    old = 'group="rails", material="wood"'
    index = BRIDGE.rindex(old)
    bridge.write_text(BRIDGE[:index] + change + BRIDGE[index + len(old):], encoding="utf-8")
    refused = three_ways("build", program=bridge.name, merge="group")
    assert refused["error"]["code"] == "GROUP_SLOT_CONFLICT"
    assert message in refused["error"]["message"]
    assert step in refused["error"]["next"]
    assert path.read_bytes() == before


def test_group_slots_keep_moving_mesh_boundaries_and_report_zero_added_draws(workspace):
    source = """from greenware import Asset, box, hinge


def build(p):
    a = Asset("hinged_board")
    root = a.part(box(1, .5, .1), group="panel", material="wood")
    a.part(box(.5, .22, .08), group="panel", material="wood", on=root, at=(0, 0, .2),
           key="hinged", moves=hinge("z", (-20, 30)))
    return a
"""
    (workspace / "hinged_board.gw.py").write_text(source, encoding="utf-8")
    grouped = sdk("build", program="hinged_board.gw.py", merge="group")
    assert grouped["levels"][0]["draw_calls"] == 2
    assert grouped["levels"][0]["draw_calls_added"] == 0
    doc, _ = read_bundle(Path(grouped["bundle"])).levels[0]
    assert [node["name"] for node in doc["nodes"]] == ["hinged_board", "hinged"]
    assert [entry["name"] for entry in doc["materials"]] == ["panel"]
    assert [mesh["primitives"][0]["material"] for mesh in doc["meshes"]] == [0, 0]


@pytest.mark.parametrize(("prior_mode", "metadata_change", "expected_mode"), [
    ("material", None, "material"),
    ("group", None, "group"),
    ("group", "sidecar-digest", "material"),
    ("material", "recipe-mode", "material"),
    ("group", "recipe-id", "material"),
])
def test_edit_repairs_a_truncated_glb_using_only_verified_mode(bridge, prior_mode, metadata_change, expected_mode):
    original = sdk("build", program=bridge.name, merge=prior_mode)
    folder = Path(original["bundle"])
    sidecar = folder / "footbridge.gw.json"
    recipe = folder / "footbridge.recipe.json"
    inventory = folder / "footbridge.files.json"
    level = folder / "footbridge.glb"
    program_bytes = bridge.read_bytes()
    members = {file: file.read_bytes() for file in (sidecar, recipe, inventory)}
    truncated = level.read_bytes()[:16]
    if metadata_change == "sidecar-digest":
        members[sidecar] += b"\n"
    elif metadata_change in ("recipe-mode", "recipe-id"):
        file, changes = ((sidecar, {"merge": "group"}) if metadata_change == "recipe-mode"
                         else (recipe, {"id": "0" * 64}))
        members[file] = json.dumps({**json.loads(members[file]), **changes}).encode("utf-8")
        listing = json.loads(members[inventory])
        listing["files"][file.name] = hashlib.sha256(members[file]).hexdigest()
        members[inventory] = json.dumps(listing).encode("utf-8")

    def damage():
        bridge.write_bytes(program_bytes)
        for file, contents in members.items():
            file.write_bytes(contents)
        level.write_bytes(truncated)

    edited = _each_way(
        "edit", damage, program=bridge.name, base=original["source"],
        replacements=[{"old": ".06, .16", "new": ".07, .16", "all": True}],
    )
    assert "error" not in edited, edited
    patched = bridge.read_text(encoding="utf-8")
    assert patched.count(".07, .16") == 2 and ".06, .16" not in patched
    assert edited["source"] != original["source"]
    repaired = read_bundle(folder)
    assert repaired.sidecar.get("merge", "material") == expected_mode
    assert repaired.generation == edited["bundle_generation"]
    expected = sdk("build", program=bridge.name, out="expected", merge=expected_mode)
    assert edited["fingerprint"] == expected["fingerprint"] != original["fingerprint"]
    for row in repaired.sidecar["levels"]:
        name = row["file"]
        assert (folder / name).read_bytes() == (Path(expected["bundle"]) / name).read_bytes()


def test_explicit_default_material_merge_keeps_the_legacy_payload(workspace):
    # Compare one in-memory legacy reference build per argument spelling, including its manifest and recipe.
    a, b = build_bundle("programs/bracket.gw.py")[2], build_bundle("programs/bracket.gw.py", merge="material")[2]
    assert a["files"] == b["files"]
    assert a["sidecar"]["fingerprint"] == "9494212156fad0f2025d8cc2f7dcf35650c08d031871bb2f616bf902a9e231a8"
    assert "merge" not in a["recipe"]
