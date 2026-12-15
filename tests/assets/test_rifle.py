"""The inert game prop combines separate animated pieces, sockets and coarse collision proxies."""
import json
from pathlib import Path

import pytest

from greenware.bundle.read import read_bundle
from helpers.three_ways import sdk, three_ways

PROGRAM = "programs/rifle.gw.py"
GROUPS = {"receiver", "barrel", "stock", "grip", "magazine", "bolt", "sight"}
SOCKETS = {"muzzle", "grip", "cheek"}


def test_the_prop_carries_its_shapes_and_animation_at_each_level(workspace):
    built = three_ways("build", program=PROGRAM)
    assert "error" not in built, built
    bundle = read_bundle(Path(built["bundle"]))
    record = json.loads((Path(built["bundle"]) / "rifle.parts.json").read_bytes())
    side = bundle.sidecar
    groups = {p["group"]: p for p in record["parts"]}
    assert GROUPS <= groups.keys()
    assert groups["receiver"]["shape"]["kind"] == "cut"
    assert groups["stock"]["shape"]["kind"] == "loft"
    assert record["levels"]["rules"]["bolt"] == {"drop": 1}
    assert {j["node"] for j in side["joints"]} == {"bolt", "magazine"}
    assert all(p["moves"]["kind"] == "slide" for p in (groups["magazine"], groups["bolt"]))
    assert {a["name"] for a in side["attachments"]} == SOCKETS
    game = side["gameplay"]
    assert game["mass_kg"] > 0 and {"receiver", "barrel", "stock"} <= game["surface"].keys()
    assert {(c["group"], c["shape"]) for c in game["collision"]} == {
        ("receiver", "capsule"), ("barrel", "capsule"), ("stock", "capsule")}
    assert len(bundle.levels) >= 2
    for index, (doc, primitives) in enumerate(bundle.levels):
        drawn = {node["name"] for node in doc["nodes"] if "mesh" in node}
        assert ("bolt" in drawn) == (index == 0)
        assert {"magazine", "rifle"} <= drawn
        assert len(primitives) > 0


@pytest.mark.engine
def test_the_prop_keeps_its_visual_nodes_sockets_and_collision_in_five_engines(workspace):
    built = sdk("build", program=PROGRAM)
    matrix = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
    assert set(e["engine"] for e in matrix["engines"]) == {"unreal", "unity", "godot", "blender", "three"}
    for engine in matrix["engines"]:
        assert_prop_import(built, engine)


def assert_prop_import(built, engine, receipt=None):
    assert engine["ok"], (engine["engine"], engine["error"], engine["mismatches"])
    checks = engine["checks"]
    assert checks["joints"]["pivot_worst_mm"] < .1
    moved = checks["joints"]["moved"]
    assert len(moved) == 4 and all(m["unmatched"] == 0 and m["corners"] == m["expected"] for m in moved.values())
    assert checks["sockets"]["sockets"] == 3 and checks["sockets"]["position_worst_mm"] < .1
    assert checks["collision"]["shapes"] == 3 and checks["collision"]["worst_mm"] < .1
    assert set(checks["levels"]) == {str(i) for i in range(1, len(built["levels"]))}
    for i, level in enumerate([checks, *(checks["levels"][str(i)] for i in range(1, len(built["levels"])))]):
        assert level["unmatched"] == 0 and level["facing"] == 1
        assert level["triangles"]["matched"] == built["levels"][i]["triangles"]
    path = Path(engine["receipt"])
    native = receipt if receipt is not None else json.loads(path.read_bytes())
    assert len(native["levels"]) == len(built["levels"])
    assert {j["node"] for j in native["joints"]} == {"bolt", "magazine"}
    assert {s["name"].removeprefix("socket_") for s in native["sockets"]} == SOCKETS
    assert {c["group"] for c in native["collision"]} == {"receiver", "barrel", "stock"}
    if engine["engine"] == "unreal":
        transitions = native["switch"]["components"]
        assert transitions["bolt"]["cutoff_m"] == pytest.approx(checks["switch"]["expected_m"][0], abs=.001)
        assert transitions["rifle"]["cutoff_m"] == transitions["magazine"]["cutoff_m"] == 0
    if receipt is None:
        assert (path.parent / native["picture"]).is_file()
