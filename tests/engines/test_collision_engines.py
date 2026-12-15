"""M0-19: the crate's collision and gameplay data reach every engine, natively where the engine has a place for
them, and each importer reports what it skipped.

The crate (tests/programs/crate.gw.py) is lopsided on purpose: a box body with three unequal sides, turned about
all three axes and off the origin; a slanted capsule handle; and a hull lid of two parts, one turned. Each engine's
receipt gives the shapes as it holds them (a box's corners, a capsule's sphere centres and radius, a hull's
corners, in its own frame and units), and the matrix compares them with the sidecar's within 0.1 mm."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from engines.common import through
from test_collision import FRAME, FRAME_PROGRAM, LIMIT, LONG_NAME, NAMED, NAMED_PROGRAM

pytestmark = pytest.mark.engine
ONE_HULL = '    asset.collision(groups=["frame"], shape="hull")\n'
WITH_CONE = ('    asset.part(revolve([(0, 0), (0.1, 0), (0, 0.4)], sides=160), at=(0, 0, 0.05), group="cone", '
             'material="wood")\n    asset.collision(groups=["frame", "cone"], shape="hull")\n')

CRATE = "programs/crate.gw.py"
# Each engine's own shape types, in the receipt's `types` (box, capsule, hull).
NATIVE = {
    "unreal": ["KBoxElem", "KConvexElem", "KSphylElem"],
    "unity": ["BoxCollider", "CapsuleCollider", "MeshCollider"],
    "godot": ["BoxShape3D", "CapsuleShape3D", "ConvexPolygonShape3D"],
    "three": ["Object3D"],  # three.js has no physics: each shape is an invisible object carrying it
    "blender": ["EMPTY", "MESH"],  # Blender's physics is for simulation: a wire mesh or a capsule's empty carries it
}
# How each engine keeps the gameplay data: natively, or as data it carries for the project.
KEPT = {
    "unreal": {"collision": "native", "mass_kg": "native", "surface": "data", "project": "data"},
    "unity": {"collision": "native", "surface": "data", "mass_kg": "data", "project": "data"},
    "godot": {"collision": "native", "surface": "data", "mass_kg": "data", "project": "data"},
    "three": {"collision": "data", "surface": "data", "mass_kg": "data", "project": "data"},
    "blender": {"collision": "data", "surface": "data", "mass_kg": "data", "project": "data"},
}


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in NATIVE])
def test_the_crates_collision_and_gameplay_land_in(workspace, engine):
    report = through(engine, CRATE, "M0-19")
    c = report["checks"]["collision"]
    assert c["shapes"] == 3 and c["worst_mm"] < 0.01, c
    assert c["types"] == NATIVE[engine], c
    g = report["checks"]["gameplay"]
    assert g["kept"] == KEPT[engine], g
    assert g["skipped"] == ["project:studio"] and report["skipped"] == ["project:studio"], report

@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in NATIVE])
def test_distinct_named_colliders_reach_native_objects_with_their_bounds(workspace, engine):
    (workspace / NAMED).write_text(NAMED_PROGRAM, encoding="utf-8")
    report = through(engine, NAMED, "M1-35")
    collision = report["checks"]["collision"]
    assert collision["shapes"] == 3 and collision["worst_mm"] < 0.1, collision
    receipt = json.loads(Path(report["receipt"]).read_text(encoding="utf-8"))
    assert {shape["name"]: shape["shape"] for shape in receipt["collision"]} == {
        "rail_stop": "box", LONG_NAME: "capsule", "flap_stop": "box",
    }
    assert all(set(shape["bounds"]) == {"min", "max"} for shape in receipt["collision"])
    joint = next(j for j in receipt["joints"] if j["node"] == "moving_flap")
    at_limits = [next(s for s in moved["collision"] if s["name"] == "flap_stop") for moved in joint["moved"]]
    assert len(at_limits) == 2 and at_limits[0]["bounds"] != at_limits[1]["bounds"]
    assert all(s["node"] == "moving_flap" for s in at_limits)


@pytest.mark.unreal
def test_a_root_only_proxy_survives_when_all_render_meshes_move(workspace):
    program = """from greenware import Asset, box, capsule, hinge

def build(p):
    asset = Asset("proxy_root")
    asset.part(box(0.4, 0.3, 0.2), group="flap", material="wood", moves=hinge("z", (-30, 45)))
    asset.collider(box(0.2, 0.15, 0.1), name="root_box", turn=(10, 5, 20))
    asset.collider(capsule(0.02, 0.12), name="root_capsule", at=(0.1, 0, -0.06))
    return asset
"""
    entry = "programs/proxy_root.gw.py"
    (workspace / entry).write_text(program, encoding="utf-8")
    report = through("unreal", entry, "M1-35")
    receipt = json.loads(Path(report["receipt"]).read_text(encoding="utf-8"))
    assert {s["name"]: s["type"] for s in receipt["collision"]} == {
        "root_box": "BoxComponent", "root_capsule": "CapsuleComponent",
    }
    assert receipt["levels"][0]["triangles"] == 12


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in NATIVE])
def test_named_collider_on_a_skinned_part_follows_its_bone(workspace, engine):
    entry = "programs/character.gw.py"
    original = (workspace / entry).read_text(encoding="utf-8")
    needle = '        a.attach("grip" + suffix, on=palm, at=(sign * 0.015, -0.024, 0.085))'
    assert original.count(needle) == 1
    (workspace / entry).write_text(original.replace(needle, needle + '\n'
        '        a.collider(box(0.06, 0.046, 0.10), at=(0, 0, 0.07), on=palm, name="palm_proxy" + suffix)'),
        encoding="utf-8")
    report = through(engine, entry, "M1-35")
    receipt = json.loads(Path(report["receipt"]).read_text(encoding="utf-8"))
    proxies = [s for s in receipt["collision"] if s["name"].startswith("palm_proxy")]
    assert {shape["name"]: shape["bone"] for shape in proxies} == {
        "palm_proxy_l": "hand_l", "palm_proxy_r": "hand_r",
    }


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in NATIVE])
def test_a_reduced_hull_reaches_each_engine_whole(workspace, engine):
    """M1-42: the hull of the tube frame, reduced from about a thousand corners, and of a cone, whose point is where
    corners would crowd, as each engine holds them. The comparison finds every corner within 0.1 mm, and none
    besides; here, that there are as many as were sent."""
    program = FRAME_PROGRAM.replace(ONE_HULL, WITH_CONE).replace("Asset, sweep", "Asset, revolve, sweep")
    (workspace / FRAME).write_text(program, encoding="utf-8")
    report = through(engine, FRAME, "M1-42")
    collision = report["checks"]["collision"]
    assert collision["shapes"] == 2 and collision["worst_mm"] < 0.1, collision
    receipt = json.loads(Path(report["receipt"]).read_text(encoding="utf-8"))
    shapes = {shape["group"]: shape for shape in receipt["collision"]}
    side = json.loads(Path("out/tube_frame/tube_frame.gw.json").read_bytes())
    sent = {shape["group"]: shape for shape in side["gameplay"]["collision"]}
    assert sent["frame"]["reduced"]["corners"] > 900 and sent["cone"]["reduced"]["corners"] == 161
    assert shapes.keys() == sent.keys() == {"frame", "cone"}
    for group, shape in shapes.items():
        assert shape["shape"] == "hull" and shape["type"] in NATIVE[engine], shape["type"]
        points = np.asarray(sent[group]["points"])
        assert 4 < len(points) <= LIMIT
        assert len(shape["points"]) == len(points), (len(shape["points"]), len(points))
        if engine == "unity":
            # Unity's own limit: a convex collider of at most 255 triangles. The receipt asks the collider how far a
            # corner stands out of the shape Unity made. Unity leaves out corners that stand out little, of any hull.
            # Measured on 19 within the limit, 4 cm to 20 m, seven of them never reduced (10 December 2026): at most
            # 0.7 mm under half a metre and 0.92 mm for each metre above it. Past 255 triangles it leaves out more, on
            # hulls 0.9 m long: 3.7 mm at 150 corners and 10 mm at 600.
            longest = float((points.max(axis=0) - points.min(axis=0)).max())
            assert 0 <= shape["cooked_off_m"] < max(0.001, longest / 1000), (group, shape["cooked_off_m"])
