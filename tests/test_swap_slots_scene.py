"""M1-51 with MS-02: a slotted asset placed in a scene, and asset.inside on a slot.

Each placement of a slotted asset brings its slot nodes to the scene's root, named for the placement (the skier placed
twice gives skier.0.jacket_a and skier.1.jacket_a), each on that placement's skin. The scene sidecar's placement keeps
`node` and `mesh_node` as for any skinned asset and lists the slots' nodes beside them, by slot (a proposal)."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np

from conftest import ROOT, validate_glbs
from greenware import Asset, box, tube
from greenware.bundle.read import parse_glb
from helpers import three_ways as tw

SKIER = ROOT / "tests" / "fixtures" / "slots" / "skier.gw.py"

TWICE = '''from greenware import Scene


def build(p):
    scene = Scene("slope")
    skier = scene.asset("skier.gw.py")
    scene.place(skier, at=(0, 0, 0))
    scene.place(skier, at=(2, 1, 0), turn=(0, 0, 90))
    scene.place(scene.asset("box.gw.py"), at=(4, 0, 0))
    return scene
'''

# Every group in a slot: the asset's own mesh is empty, and node 0 holds the bones alone.
ALL_SLOTTED = '''from greenware import Asset, box, tube


def build(p):
    a = Asset("dummy")
    hips = a.bone("hips", at=(0, 0, 0.5))
    spine = a.bone("spine", on=hips, length=0.3)
    a.part(tube(0.3, radius=0.08), group="torso", material="cloth", on=spine)
    a.part(box(0.2, 0.12, 0.1), group="pelvis", material="cloth", on=hips)
    a.slot("upper", groups=["torso"])
    a.slot("lower", groups=["pelvis"])
    return a
'''
ALONE = '''from greenware import Scene


def build(p):
    scene = Scene("stand")
    dummy = scene.asset("dummy.gw.py")
    scene.place(dummy, at=(0, 0, 0))
    scene.place(dummy, at=(1, 0, 0))
    return scene
'''


def built(workspace, name: str, text: str) -> tuple[Path, dict, dict, bytes]:
    shutil.copy(SKIER, "programs/skier.gw.py")
    Path("programs/dummy.gw.py").write_text(ALL_SLOTTED, encoding="utf-8")
    Path(f"programs/{name}.scene.gw.py").write_text(text, encoding="utf-8")
    answer = tw.sdk("build", program=f"programs/{name}.scene.gw.py")
    assert "error" not in answer, answer
    folder = Path(answer["bundle"])
    side = json.loads((folder / f"{name}.scene.gw.json").read_bytes())
    doc, binary = parse_glb((folder / f"{name}.scene.glb").read_bytes())
    (report,) = validate_glbs([(folder / f"{name}.scene.glb").resolve()])
    assert report["errors"] == 0 and report["warnings"] == 0, report
    return folder, side, doc, binary


def test_the_skier_placed_twice_brings_each_placements_slots_to_the_scenes_root(workspace):
    folder, side, doc, _ = built(workspace, "slope", TWICE)
    roots = doc["scenes"][0]["nodes"]
    skiers = [p for p in side["placements"] if side["assets"][p["asset"]]["asset"] == "skier"]
    (box_placed,) = [p for p in side["placements"] if p not in skiers]
    assert "slots" not in box_placed and "mesh_node" not in box_placed
    names = []
    for i, p in enumerate(skiers):
        assert sorted(p["slots"]) == ["jacket_a", "jacket_b"]
        placing, holding = doc["nodes"][p["node"]], doc["nodes"][p["mesh_node"]]
        assert placing["name"] == f"skier.{i}" and holding["name"] == f"skier.{i}.mesh"
        for slot, n in p["slots"].items():
            node = doc["nodes"][n]
            assert n in roots and node["name"] == f"skier.{i}.{slot}"
            assert node["skin"] == holding["skin"] and "mesh" in node
            assert not {"translation", "rotation", "scale", "matrix", "children"} & set(node)
            names.append(node["name"])
        # The placement's skin holds that placement's bones, which hang under its placing node.
        joints = doc["skins"][holding["skin"]]["joints"]
        under, todo = set(), [p["node"]]
        while todo:
            n = todo.pop()
            under.add(n)
            todo += doc["nodes"][n].get("children", [])
        assert set(joints) <= under
    assert len(names) == len(set(names)) == 4
    assert doc["skins"][doc["nodes"][skiers[0]["mesh_node"]]["skin"]] != \
        doc["skins"][doc["nodes"][skiers[1]["mesh_node"]]["skin"]]
    # Each slot's mesh is stored once and shared by both placements.
    for slot in ("jacket_a", "jacket_b"):
        assert doc["nodes"][skiers[0]["slots"][slot]]["mesh"] == doc["nodes"][skiers[1]["slots"][slot]]["mesh"]
    own = json.loads((folder / "assets/skier/skier.gw.json").read_bytes())
    assert [s["name"] for s in own["slots"]] == ["jacket_a", "jacket_b"]


def test_a_slotted_asset_with_no_mesh_of_its_own_places_its_slots_alone(workspace):
    _, side, doc, _ = built(workspace, "stand", ALONE)
    roots = doc["scenes"][0]["nodes"]
    for i, p in enumerate(side["placements"]):
        assert "mesh_node" not in p and sorted(p["slots"]) == ["lower", "upper"]
        placing = doc["nodes"][p["node"]]
        assert placing["name"] == f"dummy.{i}" and "mesh" not in placing and "skin" not in placing
        skins = {doc["nodes"][n]["skin"] for n in p["slots"].values()}
        assert len(skins) == 1 and all(n in roots for n in p["slots"].values())
    assert len(doc["skins"]) == 2


def test_the_scene_is_the_same_on_all_three_routes(workspace):
    shutil.copy(SKIER, "programs/skier.gw.py")
    Path("programs/slope.scene.gw.py").write_text(TWICE, encoding="utf-8")
    answer = tw.three_ways("build", program="programs/slope.scene.gw.py")
    assert "error" not in answer, answer


def worn(shrink: float = 1.0) -> Asset:
    """The skier's body with jacket_a worn over the torso, in a slot; `shrink` below 1 pulls the jacket into it."""
    a = Asset("worn")
    hips = a.bone("hips", at=(0, 0, 0.5))
    spine = a.bone("spine", on=hips, length=0.30)
    a.part(box(0.20, 0.12, 0.10), group="pelvis", material="cloth", on=hips)
    a.part(tube(0.30, radius=(0.09, 0.08)), group="torso", material="cloth", on=spine)
    a.part(tube(0.24, radius=(0.105 * shrink, 0.095 * shrink), at=(0, 0, 0.04)), group="jacket_a_body",
           material="jacket", on=spine)
    a.slot("jacket_a", groups=["jacket_a_body"])
    a.inside("torso", "jacket_a_body", fit="worn", margin=0.002)
    return a


def test_inside_sees_a_jacket_slot_over_the_torso():
    from test_inside import rows

    assert rows(worn()) == []
    found = rows(worn(shrink=0.8))
    assert found and all(r["inner"] == "torso" and r["outer"] == "jacket_a_body" for r in found), found
    assert all(np.isfinite(r["near_m"]).all() for r in found)
