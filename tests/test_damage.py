"""Two replaceable lids sit on one persistent frame. The first named state is active."""
from pathlib import Path
import shutil

import pytest

from conftest import validate_glbs
from engines.common import ROOT, keep
from helpers.three_ways import sdk, three_ways
from greenware import Asset
from greenware.bundle.read import read_bundle
from greenware.matrix.compare import compare_gameplay


def test_two_lids_have_their_own_meshes_and_a_shared_frame(workspace):
    shutil.copy(ROOT / "tests/fixtures/orange_crate.gw.py", workspace)
    pictures = {}
    for first in (False, True):
        result = three_ways("build", program="orange_crate.gw.py", params={"broken_first": first})
        assert "bundle" in result, result
        folder = workspace / result["bundle"]
        bundle = read_bundle(folder)
        game = bundle.sidecar["gameplay"]
        a, b = game["damage"]
        assert a["name"] == ("broken" if first else "intact")
        assert {a["node"], b["node"]} == {"damage_intact", "damage_broken"}
        assert len(game["collision"]) == 5
        doc, primitives = bundle.levels[0]
        assert len(doc["meshes"]) == 3
        for state in game["damage"]:
            assert [p["id"] for p in bundle.sidecar["parts"] if p.get("node") == state["node"]] == state["parts"]
            assert sum(len(p.indices) for p in primitives if p.node == state["node"]) == state["triangles"]
        assert sdk("check", bundle=result["bundle"])["ok"]
        summary = sdk("measure", bundle=result["bundle"])
        level, = summary["levels"]
        assert not level.get("flush_faces"), level
        assert [r["name"] for r in level["damage"]] == [a["name"], b["name"]]
        assert level["damage"][0]["triangles"] == level["triangles"] - b["triangles"]
        assert level["damage"][1]["triangles"] == level["triangles"] - a["triangles"]
        assert all(r["draw_calls"] < level["draw_calls"] for r in level["damage"])
        for editable in (False, True):
            refused = sdk("roblox", bundle=result["bundle"], editable=editable)
            assert refused["error"]["code"] == "ROBLOX_UNSUPPORTED", refused
            assert "damage=" in refused["error"]["next"]
        report, = validate_glbs([folder / "orange_crate.glb"])
        assert not report["errors"] and not report["warnings"], report
        pics = folder / "sheet.png"
        pictures[a["name"]] = pics.read_bytes()
        keep("M2-13", {a["name"]+".png": pics, a["name"]+".json": bundle.sidecar})
        fake = {"gameplay": {"surface": game["surface"], "mass_kg": 3.2}}
        bad, _ = compare_gameplay("three", fake, bundle)
        assert any("damage" in m for m in bad)
    assert pictures["intact"] != pictures["broken"]


@pytest.mark.parametrize("states", [True, [], {"intact":["lid"]},
                                    {"intact": ["lid"], "broken": []},
                                    {"intact": "lid", "broken": ["base"]},
                                    {"A": ["lid"], "broken": ["other"]}])
def test_states_require_at_least_two_lists_of_groups(states):
    with pytest.raises(ValueError, match="damage"):
        Asset("crate").gameplay(damage=states)


@pytest.mark.parametrize(("other","why"), [("lid","more than one"), ("lid2","no group")])
def test_nonexistent_or_shared_state_groups_are_refused(workspace, other, why):
    Path("lid.gw.py").write_text(f'''from greenware import Asset, box
def build(p):
    a = Asset("lid")
    a.part(box(.2,.3,.4), group="lid", material="pine")
    a.gameplay(damage={{"intact":["lid"],"broken":["{other}"]}})
    return a
''', encoding="utf8")
    result = sdk("build", program="lid.gw.py")
    assert "error" in result and why in str(result), result


def test_a_removed_state_is_a_breaking_change_and_a_fixed_copy_can_be_placed(workspace):
    Path("case.gw.py").write_text('''from greenware import Asset, box
PARAMS = {"fixed": False, "rename": False}
def build(p):
    a = Asset("case")
    a.part(box(.6,.4,.3), group="base", material="oak")
    a.part(box(.6,.4,.01), group="lid", material="pine", at=(0,0,.155))
    if not p.fixed:
        a.part(box(.25,.4,.01), group="half", material="pine", at=(.175,0,.155))
        a.gameplay(damage={"whole":["lid"], ("open" if p.rename else "broken"):["half"]})
    return a
''', encoding="utf8")
    Path("stall.scene.gw.py").write_text('''from greenware import Scene
PARAMS = {"fixed": False}
def build(p):
    scene = Scene("stall")
    scene.place(scene.asset("case.gw.py"), params={"fixed": p.fixed})
    return scene
''', encoding="utf8")
    old = sdk("build", program="case.gw.py", out="old")["bundle"]
    new = sdk("build", program="case.gw.py", params={"rename": True}, out="new")["bundle"]
    check = three_ways("check", bundle=new, against=old)
    assert check["ok"]
    assert {"kind": "damage", "change": "renamed", "name": "broken", "new_name": "open",
            "breaking": True, "inferred": True} in check["name_changes"]
    kwargs = {"program": "stall.scene.gw.py", "trust": True}
    refused = sdk("build", **kwargs)
    assert "damage=" in refused["error"]["next"], refused
    fixed = sdk("build", **kwargs, params={"fixed": True})
    assert "bundle" in fixed, fixed



def test_sliding_uses_the_base_frame_for_each_state(workspace):
    src = (ROOT / "tests/fixtures/orange_crate.gw.py").read_text(encoding="utf8")
    Path("orange_crate.gw.py").write_text(src.replace("    return a", """    from greenware import drop
    a.levels(count=2, label=drop(from_level=1))
    a.behaviour("level_slide")
    return a"""), encoding="utf8")
    result = three_ways("build", program="orange_crate.gw.py")
    assert "bundle" in result, result
    near, far = result["measures"]["levels"]
    assert len(far["damage"]) == 2
    assert near["damage"][0]["triangles"] > far["damage"][0]["triangles"]
    assert near["damage"][1] == far["damage"][1]


def test_cover_calibration_ignores_pieces_outside_the_selected_state(workspace):
    program = """from greenware import Asset, box, ribbon
PARAMS = {"width": 0.1}
def build(p):
    a = Asset("planter")
    a.part(box(.3,.3,.2), group="base", material="oak", at=(0.,0.,.1))
    for i in range(8):
        a.part(ribbon(.4, .08), group="leaves", material="fern", at=(.04*i-.14,0.,.2), turn=i*45)
    a.part(box(.2,.08,.1), group="label", material="oak", at=(.0,.18,.14))
    a.part(box(p.width,.1,1.6), group="broken", material="oak", at=(0.,0.,.8))
    a.gameplay(damage={"intact":["label"],"spilled":["broken"]})
    a.levels(count=2, leaves="thin")
    a.targets(cover_by_band=.95)
    return a
"""
    Path("planter.gw.py").write_text(program, encoding="utf8")
    small, large = [sdk("build", program="planter.gw.py", params={"width": n}, out=folder)
                    for n, folder in ((.1, "small"), (2., "large"))]
    for r in (small, large):
        assert "bundle" in r, r
    sides = [read_bundle(workspace / r["bundle"]).sidecar for r in (small, large)]
    assert len(sides[0]["levels"]) == 2
    assert sides[0]["levels"][1]["cover"] == sides[1]["levels"][1]["cover"]
    for side, r in zip(sides, (small, large)):
        measured = sdk("measure", bundle=r["bundle"], detail="full")
        assert [lv["cover"] for lv in measured["levels"]] == [
            lv["cover"] for lv in sdk("measure", bundle=small["bundle"], detail="full")["levels"]]
