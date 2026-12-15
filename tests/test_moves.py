"""M0-17: slides and hinges arrive as moving parts with their pivots and limits.

A moving part stays its own glTF node with its pivot at the joint, the parts on it riding in its node; the
sidecar writes each joint's axis and limits; each engine's receipt gives the node, its pivot and the limits
and, moved to each limit, the node lands where the bundle says."""
from __future__ import annotations

import json
import math
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from pydantic import ValidationError

from greenware import Asset, box, hinge, slide
from greenware.bundle.frame import from_gltf
from greenware.bundle.ids import fingerprint
from greenware.bundle.read import doc_nodes, read_bundle
from greenware.draw.merge import draw_level
from greenware.matrix.corners import bundle_corners, moved_corners
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways

CABINET = "programs/cabinet.gw.py"
# The seven programs this test was written for: an asset with attachment points, the
# bracket, has a node tree without moving parts.
OTHERS = ["box.gw.py", "bush.gw.py", "frame.gw.py", "made.gw.py", "plant.gw.py", "port.gw.py", "tagged.gw.py"]
NODES = {"door": "cabinet", "drawer": "cabinet", "lid": "cabinet", "flap": "lid", "panel": "cabinet"}
RIDES = {0: None, 1: "door", 2: "door", 3: "drawer", 4: "drawer", 5: "lid", 6: "flap", 7: "panel"}


def turn_z(deg: float) -> np.ndarray:
    a = math.radians(deg)
    return np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])


def test_a_slanted_axis_is_the_same_on_every_python():
    """A slanted axis is made unit length with plain arithmetic, so 3.11 and 3.13 store the same bits (3.12's
    compensated sum() moved the cabinet's flap axis, and with it its fingerprint, in the last bit)."""
    assert hinge((1, 0.3, 0.2), (0, 10)).axis == [0.9407208683835973, 0.28221626051507914, 0.18814417367671946]

def test_slide_and_hinge_say_how_a_part_moves():
    assert slide("z", (-0.2, 0)).to_record() == {"kind": "slide", "axis": [0.0, 0.0, 1.0], "limits": [-0.2, 0.0]}
    assert slide("-y", (0, 0.09)).axis == [0.0, -1.0, 0.0]
    assert hinge("+x", (0, 90)).axis == [1.0, 0.0, 0.0]
    assert hinge((3, 0, 4), (-10, 10)).axis == [0.6, 0.0, 0.8]
    for bad in [lambda: slide("w", (0, 1)), lambda: slide((0, 0, 0), (0, 1)), lambda: hinge("z", (10, 90)),
                lambda: hinge("z", (0, 0)), lambda: slide("x", (0.2, -0.1)), lambda: slide("x", (0, float("nan")))]:
        with pytest.raises(ValueError):
            bad()
    a = Asset("a")
    with pytest.raises(TypeError):
        a.part(box(1, 1, 1), group="lid", material="wood", moves={"kind": "hinge"})
    part = {"id": 0, "shape": {"kind": "box", "params": {"size": [1, 1, 1]}}, "group": "lid", "material": "wood"}
    record = {"greenware": "parts-2", "asset": "a", "source": "", "params": {}, "parts": [part]}
    for moves in ({"kind": "hinge", "axis": [0, 0, 2], "limits": [0, 90]},
                  {"kind": "hinge", "axis": [0, 0, 1], "limits": [10, 90]},
                  {"kind": "spin", "axis": [0, 0, 1], "limits": [0, 90]}):
        with pytest.raises(ValidationError):
            PartsRecord.model_validate({**record, "parts": [{**part, "moves": moves}]})


def test_the_cabinet_keeps_each_moving_part_in_its_own_node_three_ways(workspace):
    r = three_ways("build", program=CABINET)
    assert r["parts"] == 8 and r["materials"] == ["wood", "metal"]
    b = read_bundle(workspace / r["bundle"])
    doc, prims = b.levels[0]
    names = [n["name"] for n in doc["nodes"]]
    assert names == ["cabinet", *NODES]
    parents = {doc["nodes"][c]["name"]: n["name"] for n in doc["nodes"] for c in n.get("children", [])}
    assert parents == NODES
    assert [m["name"] for m in doc["meshes"]] == names  # every node holds its own mesh
    part = b.sidecar["values"]["part"]
    for p in prims:  # each node's mesh holds exactly the parts riding in it
        ids = set(np.rint(p.uv_sets[part["set"]][:, "xy".index(part["channel"])]).astype(int).tolist())
        assert {RIDES[i] for i in ids} == {p.node}, (p.node, ids)
    assert {p["id"]: p.get("node") for p in b.sidecar["parts"]} == RIDES
    joints = {j["node"]: j for j in b.sidecar["joints"]}
    assert {n: j["parent"] for n, j in joints.items()} == NODES
    assert joints["door"] | {"pivot": None} == {"part": 1, "key": "door", "node": "door", "parent": "cabinet", "kind": "hinge",
                                                  "axis": [0.0, 0.0, 1.0], "limits": [-110.0, 12.0], "pivot": None}
    assert joints["drawer"]["kind"] == "slide" and joints["drawer"]["limits"] == [-0.02, 0.33]
    assert np.allclose(np.linalg.norm(joints["flap"]["axis"]), 1.0)
    # The door's pivot is its hinge, at the body's front left corner, turned 25 degrees with the body.
    hinge_at = turn_z(25) @ np.array([-0.4, -0.225 - 0.012, 0.0]) + [0, 0, 0.05]
    assert np.allclose(joints["door"]["pivot"], hinge_at, atol=1e-6)


def test_moving_parts_read_back_at_rest_where_they_were_drawn(workspace):
    """Each node holds its vertices in its own frame; put back in place, they are where the parts were drawn."""
    built = sdk("build", program=CABINET)
    b = read_bundle(workspace / built["bundle"])
    record = PartsRecord.model_validate(json.loads((workspace / built["bundle"] / "cabinet.parts.json")
                                                   .read_text(encoding="utf-8")))
    drawn = draw_level(record).primitives
    rest = b.at_rest(0)
    assert [(p.node, p.material) for p, _, _ in rest] == [(p.node, p.material) for p in drawn]
    for (p, pos, nrm), d in zip(rest, drawn):
        assert np.abs(from_gltf(pos) - d.mesh.positions).max() < 1e-6, p.node
        assert np.abs(from_gltf(nrm) - d.mesh.normals).max() < 1e-6, p.node
    for (p, _, _), d in zip(rest, drawn):
        if p.node:  # stored in the node's frame: not where it stands in the asset
            assert not np.allclose(from_gltf(p.positions.astype(np.float64)), d.mesh.positions, atol=1e-3)


def test_each_joint_lands_where_its_axis_and_limit_say(workspace):
    """Worked by hand: the door swung to -110 degrees about the body's (turned) Z, the lid to -95 about its X
    with the flap riding on it, the drawer out 0.33 m along the body's -Y with its knob."""
    b = read_bundle(workspace / sdk("build", program=CABINET)["bundle"])
    joints = {j["node"]: j for j in b.sidecar["joints"]}

    def nearest(c, point):
        return float(np.abs(c.position - point).max(axis=1).min())

    a = math.radians(-110)
    corner = np.array([0.38 * math.cos(a) + 0.01 * math.sin(a), 0.38 * math.sin(a) - 0.01 * math.cos(a), 0.0])
    door = moved_corners(b, "door", -110)
    assert nearest(door, joints["door"]["pivot"] + turn_z(25) @ corner) < 2e-6
    a = math.radians(-95)
    edge = np.array([0.4, -0.45 * math.cos(a) - 0.02 * math.sin(a), -0.45 * math.sin(a) + 0.02 * math.cos(a)])
    lid = moved_corners(b, "lid", -95)
    assert nearest(lid, joints["lid"]["pivot"] + turn_z(25) @ edge) < 2e-6
    assert len(lid.position) == 2 * len(moved_corners(b, "flap", 0).position)  # the flap rides on the lid
    rest = bundle_corners(b)
    part = b.sidecar["values"]["part"]
    knob = rest.position[np.rint(rest.uv[part["set"]][:, "xy".index(part["channel"])]) == 4]
    knob_tip = knob[np.argmin(knob @ (turn_z(25) @ [0, 1, 0]))]  # the knob's front, at rest
    drawer = moved_corners(b, "drawer", 0.33)
    assert nearest(drawer, knob_tip + turn_z(25) @ np.array([0.0, -0.33, 0.0])) < 2e-6
    still = moved_corners(b, "panel", 0)
    assert all(nearest(rest, q) < 2e-6 for q in still.position)  # at 0, a joint is where it was drawn


@pytest.mark.parametrize("program", OTHERS)
def test_assets_without_moving_parts_keep_one_node(workspace, program):
    b = read_bundle(workspace / sdk("build", program=f"programs/{program}")["bundle"])
    for doc, prims in b.levels:
        assert len(doc["nodes"]) == 1 and len(doc["meshes"]) == 1 and "children" not in doc["nodes"][0]
        assert all(p.node is None for p in prims)
    assert "joints" not in b.sidecar and all("node" not in p for p in b.sidecar["parts"])


def test_the_node_tree_is_part_of_the_fingerprint(workspace):
    built = three_ways("build", program=CABINET)
    b = read_bundle(workspace / built["bundle"])
    prims = [prims for _, prims in b.levels]
    side = b.sidecar
    tree = doc_nodes(b.levels[0][0])
    assert fingerprint(prims, side, nodes=tree) == side["fingerprint"] == built["fingerprint"]
    assert fingerprint(prims, side) != side["fingerprint"]  # the first form leaves the tree out
    tree[0].translation[0] += 0.002
    assert fingerprint(prims, side, nodes=tree) != side["fingerprint"]
    r = three_ways("check", bundle=built["bundle"])
    assert r["ok"] and r["moved"] == [] and r["recorded"] == r["files"] == r["rebuilt"] == built["fingerprint"]


# The compare: a receipt made from the bundle's own corners in the program frame (Blender's), then spoiled.

def _receipt(built: dict, b, joints: dict) -> dict:
    rest = bundle_corners(b)
    return {"asset": built["asset"], "bounds": built["bounds"], "picture": "picture.png",
            "levels": [{"level": 0, "triangles": built["levels"][0]["triangles"], "materials": built["materials"]}],
            "corners": {"position": rest.position.tolist(), "normal": rest.normal.tolist(),
                        "uv": {str(k): a.tolist() for k, a in rest.uv.items()}, "material": rest.material.tolist()},
            "two_sided": [], "joints": list(joints.values())}


def _engine_joint(b, j: dict, sense: float = 1.0) -> dict:
    def corners(at):
        c = moved_corners(b, j["node"], at)
        return {"position": c.position.tolist(), "normal": c.normal.tolist()}

    return {"node": j["node"], "parent": j["parent"], "kind": j["kind"], "limits": list(j["limits"]),
            "pivot": list(j["pivot"]), "moved": [{"at": at, "corners": corners(sense * at)} for at in j["limits"]]}


def _spoil(name, joints, b):
    door = joints["door"]
    if name == "a pivot 2 mm off":
        door["pivot"] = [door["pivot"][0] + 0.002, *door["pivot"][1:]]
    elif name == "a hinge turning the wrong way":
        joints["door"] = _engine_joint(b, door, sense=-1.0)
    elif name == "a slide moving the wrong way":
        joints["drawer"] = _engine_joint(b, joints["drawer"], sense=-1.0)
    elif name == "limits stored wrong":
        door["limits"] = [-110.0, 21.0]
    elif name == "the wrong parent":
        joints["flap"]["parent"] = "cabinet"
    elif name == "a joint missing":
        del joints["panel"]
    elif name == "an extra joint":
        joints["knob"] = {**door, "node": "knob"}
    elif name == "no corners at a limit":
        door["moved"] = door["moved"][:1]
    elif name == "the rider left behind":  # the flap's corners missing from the lid's move
        lid = joints["lid"]
        keep = len(moved_corners(b, "lid", 0).position) - len(moved_corners(b, "flap", 0).position)
        for m in lid["moved"]:
            m["corners"] = {k: v[:keep] for k, v in m["corners"].items()}
    return {"a pivot 2 mm off": "joint door: pivot off by", "a hinge turning the wrong way": "joint door at",
            "a slide moving the wrong way": "joint drawer at", "limits stored wrong": "joint door: limits",
            "the wrong parent": "joint flap: parent", "a joint missing": "joint panel: missing",
            "an extra joint": "joints: ['knob']", "no corners at a limit": "joint door at 12: no corners",
            "the rider left behind": "joint lid at"}.get(name)


@pytest.mark.parametrize("spoil", ["exact", "a pivot 2 mm off", "a hinge turning the wrong way",
                                   "a slide moving the wrong way", "limits stored wrong", "the wrong parent",
                                   "a joint missing", "an extra joint", "no corners at a limit",
                                   "the rider left behind"])
def test_the_matrix_finds_a_joint_that_slipped(workspace, spoil):
    from greenware import matrix

    built = sdk("build", program=CABINET)
    b = read_bundle(workspace / built["bundle"])
    joints = {j["node"]: _engine_joint(b, j) for j in b.sidecar["joints"]}
    expect = _spoil(spoil, joints, b)
    receipt = _receipt(built, b, joints)

    def readback(engine, bundle_dir, out):
        from helpers.stand_in import comparison, loaded

        out.mkdir(parents=True, exist_ok=True)
        return {**receipt, "loaded": loaded(bundle_dir), **comparison(engine, bundle_dir, out)}, 0.0

    with patch("greenware.matrix.run.run_engine", readback):
        (e,) = matrix(built["bundle"], ["blender"]).engines
    if expect is None:
        assert e.ok, e.mismatches
        assert e.checks["joints"]["pivot_worst_mm"] < 0.01
        assert all(m["unmatched"] == 0 for m in e.checks["joints"]["moved"].values())
        assert len(e.checks["joints"]["moved"]) == 10
    else:
        assert not e.ok and any(m.startswith(expect) for m in e.mismatches), e.mismatches


@pytest.mark.engine
def test_moving_parts_land_alike_in_all_five(workspace):
    """The cabinet through every engine: each engine's receipt gives every moving part's node, its
    parent, pivot and limits as the bundle has them; each engine moves each part to each limit itself, and the
    part and the parts on it land at the bundle's corners."""
    from engines.common import keep

    built = sdk("build", program=CABINET)
    result = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
    assert sorted(e["engine"] for e in result["engines"]) == ["blender", "godot", "three", "unity", "unreal"]
    for e in result["engines"]:
        assert e["ok"], (e["engine"], e["mismatches"], e["error"])
        assert e["checks"]["unmatched"] == 0 and e["checks"]["facing"] == 1.0, e
        joints = e["checks"]["joints"]
        assert joints["pivot_worst_mm"] < 0.01, (e["engine"], joints)
        assert len(joints["moved"]) == 2 * len(NODES), (e["engine"], sorted(joints["moved"]))
        assert all(m["unmatched"] == 0 and m["corners"] == m["expected"] > 0 for m in joints["moved"].values()), e
    keep("M0-17", {"cabinet.matrix.json": result, "cabinet.matrix.png": Path(result["sheet"]),
                   "cabinet.build.json": built})
