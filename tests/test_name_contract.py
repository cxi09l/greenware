"""M1-43: compare the public names independently of the bundle's integrity."""
from __future__ import annotations

from pathlib import Path

from greenware.bundle.name_contract import compare_names, name_contract
from helpers.three_ways import sdk, three_ways


PROGRAM = "programs/name_contract.gw.py"
SOURCE = """from greenware import Asset, box, hinge

PARAMS = {"later": 0}

def build(p):
    asset = Asset("name_contract")
    body = asset.part(box(.4, .3, .22), group="body", material="stone" if p.later else "metal")
    asset.part(box(.22, .03, .12), on=body, at=(0, -.18, .08), group="lid", material="wood",
               moves=hinge("z", (-25, 75)), key="cover" if p.later else "flap")
    asset.attach("pin" if p.later else "peg", on=body, at=(0, 0, .12))
    if p.later:
        asset.collider(box(.18, .1, .08), on=body, name="body_stop")
    else:
        asset.part(box(.1, .04, .04), on=body, at=(0, .2, 0), group="trim", material="wood")
    return asset
"""
CHANGES = [
    {"kind": "group", "change": "removed", "name": "trim", "breaking": True},
    {"kind": "attachment", "change": "renamed", "name": "peg", "new_name": "pin", "breaking": True, "inferred": True},
    {"kind": "joint", "change": "renamed", "name": "flap", "new_name": "cover", "breaking": True, "inferred": True},
    {"kind": "material_role", "change": "renamed", "name": "metal", "new_name": "stone", "breaking": True,
     "inferred": True},
    {"kind": "collider", "change": "added", "name": "body_stop", "breaking": False},
]


def make_revisions(workspace):
    (workspace / PROGRAM).write_text(SOURCE, encoding="utf-8")
    earlier = sdk("build", program=PROGRAM, out="earlier")
    later = sdk("build", program=PROGRAM, params={"later": 1}, out="later")
    assert "error" not in earlier, earlier
    assert "error" not in later, later
    return earlier["bundle"], later["bundle"]


def test_compare_an_earlier_bundle_three_ways(workspace):
    earlier, later = make_revisions(workspace)
    result = three_ways("check", bundle=later, against=earlier)
    assert result["ok"] and result["name_changes"] == CHANGES
    compare_same = three_ways("check", bundle=later, against=later)
    assert compare_same["ok"] and compare_same["name_changes"] == []


def test_compare_an_earlier_bundle_with_a_revised_program_three_ways(workspace):
    earlier, _ = make_revisions(workspace)
    result = three_ways("check", bundle=earlier, program=PROGRAM, params={"later": 1})
    assert not result["ok"] and result["name_changes"] == CHANGES
    assert three_ways("check", bundle=earlier, params={"later": 1})["name_changes"] == CHANGES


def test_comparison_refuses_a_different_asset_three_ways(workspace):
    earlier, _ = make_revisions(workspace)
    other = sdk("build", program="programs/box.gw.py")
    result = three_ways("check", bundle=earlier, against=other["bundle"])
    assert result["error"]["code"] == "BAD_ARGUMENT"
    assert "expected 'name_contract'" in result["error"]["message"]


def test_two_equally_plausible_renames_do_not_become_one():
    def sidecar(*names):
        return {"attachments": [{"name": name, "part": 0, "position": [0, 0, 0]} for name in names]}

    changes = compare_names(name_contract(sidecar("old")), name_contract(sidecar("first", "second")))
    assert changes == [
        {"kind": "attachment", "change": "removed", "name": "old", "breaking": True,
         "possible_renames": ["first", "second"]},
        {"kind": "attachment", "change": "added", "name": "first", "breaking": False},
        {"kind": "attachment", "change": "added", "name": "second", "breaking": False},
    ]


def test_native_packages_share_the_authoring_comparison():
    root = Path(__file__).resolve().parents[1]
    authoring = (root / "src/greenware/bundle/name_contract.py").read_bytes()
    for pkg in ("shared", "greenware-blender/greenware_blender", "greenware-unreal/greenware_unreal"):
        assert (root / "importers" / pkg / "greenware_name_contract.py").read_bytes() == authoring



def test_reused_part_id_does_not_override_changed_group_evidence():
    before = {"parts": [{"id": 0, "group": "old_group", "material": "wood"}]}
    after = {"parts": [{"id": 0, "group": "new_group", "material": "stone"}]}
    assert compare_names(name_contract(before), name_contract(after)) == [
        {"kind": "group", "change": "removed", "name": "old_group", "breaking": True},
        {"kind": "group", "change": "added", "name": "new_group", "breaking": False},
    ]
