"""The reference character is a bilateral, animated humanoid with bone-bound hand markers and collision."""
import json
from copy import deepcopy
from pathlib import Path

import pytest

from greenware.bundle.read import read_bundle
from greenware.matrix.skin import _bound_objects
from helpers.three_ways import sdk, three_ways

PROGRAM = "programs/character.gw.py"
ROLES = {"hips", "spine", "head"} | {
    side + "_" + name for side in ("left", "right")
    for name in ("upper_arm", "lower_arm", "hand", "upper_leg", "lower_leg", "foot")}


def test_character_carries_both_hands_the_skin_and_collision(workspace):
    report = three_ways("build", program=PROGRAM)
    assert "error" not in report, report
    bundle = read_bundle(Path(report["bundle"]))
    side = bundle.sidecar
    assert {b["role"] for b in side["skeleton"]["bones"]} >= ROLES
    assert len(bundle.skin.bones) >= len(ROLES)
    slots = {s["node"]: s["parent"] for s in side["attachments"]}
    assert slots == {"socket_grip_l": "hand_l", "socket_grip_r": "hand_r"}
    shapes = side["gameplay"]["collision"]
    assert {s["bone"] for s in shapes} >= {"hips", "head", "shin_l", "shin_r", "forearm_l", "forearm_r"}
    assert {(s["bone"], s["shape"]) for s in shapes} >= {("spine", "hull"), ("head", "box"), ("shin_l", "capsule")}
    doc = bundle.levels[0][0]
    parents = {doc["nodes"][c]["name"]: n["name"] for n in doc["nodes"] for c in n.get("children", [])}
    assert all(parents[socket] == hand for socket, hand in slots.items())
    assert all(doc["nodes"][i]["name"] not in slots for i in doc["skins"][0]["joints"])


@pytest.mark.engine
def test_character_poses_hand_frames_and_hit_shapes_in_all_engines(workspace):
    built = sdk("build", program=PROGRAM)
    bundle = read_bundle(Path(built["bundle"]))
    matrix = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
    assert {e["engine"] for e in matrix["engines"]} == {"unreal", "unity", "godot", "blender", "three"}
    for engine in matrix["engines"]:
        assert engine["ok"], (engine["engine"], engine["error"], engine["mismatches"])
        native = json.loads(Path(engine["receipt"]).read_bytes())
        skin = engine["checks"]["skin"]
        assert skin["skinned_by"] == "engine"
        if engine["engine"] == "unreal":
            assert native["skin"]["clip"]["codecs"] == ["AnimCompress_BitwiseCompressOnly"]
            assert native["skin"]["vertex_reader"] == "USkinnedMeshComponent::GetCPUSkinnedVertices"
        assert skin["places"] == skin["places_covered"] and max(skin["pose_worst_mm"].values()) <= .5
        assert engine["checks"]["sockets"]["sockets"] == 2
        assert engine["checks"]["collision"]["shapes"] >= 6
        assert skin["attachment_pose_worst_mm"] <= .5 and skin["collision_pose_worst_mm"] <= .5
        assert (Path(engine["receipt"]).parent / native["picture"]).is_file()
        combined = deepcopy(native["skin"]["poses"][-1])
        combined["sockets"] = native["sockets"]
        combined["collision"] = native["collision"]
        errors, _ = _bound_objects(engine["engine"], bundle, [combined])
        assert any("attachment " in e for e in errors), "a hand marker frozen at rest escaped the pose comparison"
        assert any("collision " in e for e in errors), "a collider frozen at rest escaped the pose comparison"
