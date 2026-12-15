"""M1-25: measure reports each attachment point's frame, each group's bounds, and a mesh() part that crosses itself.

`measure`
answers in the asset's own frame (metres, Z up, front -Y) with the place in the GLB's scene (Y up, front +Z)
beside it.

The fixture is worked by hand below: a part moved and turned, a child turned on it, and three attachment points.
The GLB's own nodes are read back as a second, independent check of the `gltf` numbers."""
from __future__ import annotations

import asyncio
import json
import os
import struct
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from helpers.three_ways import cli_args, sdk, three_ways

TURNED = '''from greenware import Asset, box


def build(p):
    a = Asset("turned")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    base = a.part(box(0.4, 0.2, 0.1), group="base", material="grey", at=(1, 2, 0.5), turn=(0, 0, 90))
    arm = a.part(box(0.1, 0.1, 0.6), group="arm", material="grey", on=base, at=(0, 0.5, 0), turn=(90, 0, 0))
    a.attach("grip", on=base, at=(0.2, 0, 0.1))
    a.attach("tip", on=arm, at=(0, 0, 0.3))
    a.attach("plain", on=base)
    return a
'''

# Worked by hand. The base sits at (1, 2, 0.5), turned 90 degrees about Z: its +X points along +Y, its -Y (front)
# along +X. The arm sits on the base at (0, 0.5, 0), which is (1 - 0.5, 2, 0.5) in the asset's frame, and is
# turned 90 about X on top of the base's turn: its +Z points along +X, its front (-Y) points down.
#   grip  = (1, 2, 0.5) + Rz90 (0.2, 0, 0.1) = (1, 2.2, 0.6)
#   tip   = (0.5, 2, 0.5) + 0.3 along the arm's +Z, which is +X = (0.8, 2, 0.5)
# The GLB's frame is (x, y, z) -> (x, z, -y).
WANT = {
    "grip": dict(group="base", position_m=[1, 2.2, 0.6], front=[1, 0, 0], up=[0, 0, 1], right=[0, 1, 0],
                 turn_deg=[0, 0, 90], gltf=dict(position_m=[1, 0.6, -2.2], front=[1, 0, 0], up=[0, 1, 0])),
    "tip": dict(group="arm", position_m=[0.8, 2, 0.5], front=[0, 0, -1], up=[1, 0, 0], right=[0, 1, 0],
                turn_deg=[90, 0, 90], gltf=dict(position_m=[0.8, 0.5, -2], front=[0, -1, 0], up=[1, 0, 0])),
    "plain": dict(group="base", position_m=[1, 2, 0.5], front=[1, 0, 0], up=[0, 0, 1], right=[0, 1, 0],
                  turn_deg=[0, 0, 90], gltf=dict(position_m=[1, 0.5, -2], front=[1, 0, 0], up=[0, 1, 0])),
}
# The base's box is 0.4 x 0.2 x 0.1 turned a quarter about Z, so 0.2 wide and 0.4 deep. The arm's 0.6 length lies
# along X, centred on (0.5, 2, 0.5).
GROUPS = {
    "base": dict(parts=1, min=[0.9, 1.8, 0.45], max=[1.1, 2.2, 0.55], size=[0.2, 0.4, 0.1]),
    "arm": dict(parts=1, min=[0.2, 1.95, 0.45], max=[0.8, 2.05, 0.55], size=[0.6, 0.1, 0.1]),
}
LEFT_OUT = ("node", "right")  # the summary's rows leave these out: they follow from the rest of the row


def close(found, want, tol=1e-4) -> bool:
    return np.abs(np.asarray(found, dtype=float) - np.asarray(want, dtype=float)).max() <= tol


@pytest.fixture
def turned(workspace):
    (workspace / "programs" / "turned.gw.py").write_text(TURNED, encoding="utf-8")
    return sdk("build", program="programs/turned.gw.py")["bundle"]


def glb_document(bundle: str) -> dict:
    """The GLB's JSON, read from the file with nothing of Greenware's."""
    data = next(Path(bundle).glob("*.glb")).read_bytes()
    length = struct.unpack_from("<I", data, 12)[0]
    return json.loads(data[20:20 + length])


def glb_nodes(bundle: str) -> dict[str, np.ndarray]:
    """Each named node's 4x4 in the GLB's own frame, read from the file with nothing of Greenware's."""
    data = next(Path(bundle).glob("*.glb")).read_bytes()
    length = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:20 + length])
    nodes = doc["nodes"]

    def local(n) -> np.ndarray:
        if "matrix" in n:
            return np.asarray(n["matrix"], dtype=float).reshape(4, 4).T
        m = np.eye(4)
        x, y, z, w = n.get("rotation", [0, 0, 0, 1])
        m[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
        m[:3, :3] *= np.asarray(n.get("scale", [1, 1, 1]), dtype=float)
        m[:3, 3] = n.get("translation", [0, 0, 0])
        return m

    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}

    def world(i) -> np.ndarray:
        return (world(parent[i]) if i in parent else np.eye(4)) @ local(nodes[i])

    return {n["name"]: world(i) for i, n in enumerate(nodes) if "name" in n}


def mcp_text(op: str, **kw) -> str:
    """One operation's MCP text as a harness receives it: the characters the size limits count."""
    from fastmcp import Client

    from greenware.ops.mcp import server

    async def go():
        async with Client(server()) as client:
            res = await client.call_tool(op, kw, raise_on_error=False)
        (text,) = [c.text for c in res.content if getattr(c, "type", None) == "text"]
        assert not res.is_error, text[:2000]
        return text

    return asyncio.run(go())


def stored(folder):
    """A built bundle as the measures read it: level 0's surfaces by part, the parts record, each part's place."""
    from greenware.bundle.read import read_bundle
    from greenware.draw.merge import world_transforms
    from greenware.measure.surface import read_surfaces
    from greenware.record.schema import PartsRecord

    folder = Path(folder)
    bundle = read_bundle(folder)
    record = PartsRecord.model_validate_json(next(folder.glob("*.parts.json")).read_bytes())
    return bundle, record, world_transforms(record, 0), read_surfaces(bundle, 0, record.parts)[0]


def test_each_attachment_point_is_reported_in_both_frames_as_worked_by_hand(turned):
    res = three_ways("measure", bundle=turned, detail="full")  # the full measure keeps every field of a row
    found = {a["name"]: a for a in res["attachments"]}
    assert list(found) == ["grip", "tip", "plain"]
    for name, want in WANT.items():
        got = found[name]
        assert got["group"] == want["group"] and got["node"] == f"socket_{name}", got
        for key in ("position_m", "front", "up", "right", "turn_deg"):
            assert close(got[key], want[key]), (name, key, got[key], want[key])
        for key in ("position_m", "front", "up"):
            assert close(got["gltf"][key], want["gltf"][key]), (name, "gltf", key, got["gltf"][key])
        assert "under" not in got["gltf"], got  # its node sits in the asset's root
    assert "attachments_not_shown" not in res
    # The summary gives the same rows without what follows from the rest: the node's name and `right`.
    brief = three_ways("measure", bundle=turned)
    assert brief["attachments"] == [{k: v for k, v in a.items() if k not in LEFT_OUT} for a in res["attachments"]]
    assert "attachments_not_shown" not in brief and brief["groups"] == res["groups"]


def test_the_gltf_numbers_are_the_ones_the_glb_file_holds(turned):
    """The GLB's node for each attachment point, read straight from the file: its place is `gltf.position_m`,
    its +Z is the reported front and its +Y the reported up."""
    res = sdk("measure", bundle=turned, detail="full")
    nodes = glb_nodes(turned)
    for a in res["attachments"]:
        m = nodes[a["node"]]
        assert close(m[:3, 3], a["gltf"]["position_m"]), a["name"]
        assert close(m[:3, :3] @ [0, 0, 1], a["gltf"]["front"]), a["name"]
        assert close(m[:3, :3] @ [0, 1, 0], a["gltf"]["up"]), a["name"]


HINGED = '''from greenware import Asset, box, hinge


def build(p):
    a = Asset("hinged")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    wall = a.part(box(2.0, 0.1, 2.0, at=(0, 0, 1.0)), group="wall", material="grey", at=(4, 0, 0))
    door = a.part(box(0.8, 0.04, 1.8, at=(0.4, 0, 0.9)), group="door", material="grey", on=wall,
                  at=(0.5, -0.2, 0.1), turn=(0, 0, 30), moves=hinge("z", angle=(-90, 10)))
    a.attach("handle", on=door, at=(0.7, -0.02, 1.0))
    a.attach("plate", on=wall, at=(0, -0.05, 1.5))
    return a
'''


def test_a_point_on_a_moving_part_is_placed_in_the_scene_and_names_its_parent_node(workspace):
    """A door hinged on a wall, with a handle on the door. The door is a node of its own in the GLB, so the
    handle's node holds only its place on the door. `gltf` gives its place in the GLB's scene at rest, after the
    door, and `under` names the door's node. Worked by hand:
      the door's origin = the wall's (4, 0, 0) + (0.5, -0.2, 0.1) = (4.5, -0.2, 0.1), turned 30 degrees about Z
      handle = (4.5, -0.2, 0.1) + Rz30 (0.7, -0.02, 1.0)
             = (4.5 + 0.7 cos 30 + 0.02 sin 30, -0.2 + 0.7 sin 30 - 0.02 cos 30, 1.1) = (5.1162, 0.1327, 1.1)
      its front, the door's -Y, = (sin 30, -cos 30, 0) = (0.5, -0.866, 0)
    The GLB's frame is (x, y, z) -> (x, z, -y): the scene place is (5.1162, 1.1, -0.1327), the front
    (0.5, 0, 0.866), and the node's own translation is the handle's `at`, (0.7, 1.0, 0.02)."""
    (workspace / "programs" / "hinged.gw.py").write_text(HINGED, encoding="utf-8")
    bundle = sdk("build", program="programs/hinged.gw.py")["bundle"]
    res = three_ways("measure", bundle=bundle)
    handle, plate = res["attachments"]
    assert handle["name"] == "handle" and handle["group"] == "door"
    assert close(handle["position_m"], [5.1162, 0.1327, 1.1]) and close(handle["front"], [0.5, -0.866, 0])
    assert close(handle["up"], [0, 0, 1]) and close(handle["turn_deg"], [0, 0, 30], 1e-3)
    assert handle["gltf"]["under"] == "door", handle
    assert close(handle["gltf"]["position_m"], [5.1162, 1.1, -0.1327]), handle
    assert close(handle["gltf"]["front"], [0.5, 0, 0.866]) and close(handle["gltf"]["up"], [0, 1, 0])
    # The wall does not move: its point's node sits in the asset's root, and nothing is named.
    assert "under" not in plate["gltf"] and close(plate["gltf"]["position_m"], [4, 1.5, 0.05]), plate
    # The file itself: the handle's node is a child of the door's, and holds its own place on the door.
    nodes = glb_document(bundle)["nodes"]
    door = next(n for n in nodes if n.get("name") == "door")
    node = next(n for n in nodes if n.get("name") == "socket_handle")
    assert nodes.index(node) in door["children"]
    assert close(node["translation"], [0.7, 1.0, 0.02]), node
    assert not close(node["translation"], handle["gltf"]["position_m"])
    assert close(glb_nodes(bundle)["socket_handle"][:3, 3], handle["gltf"]["position_m"])
    text = sdk_text("measure", bundle=bundle)
    assert ("in the GLB's scene (Y up, front +Z), at rest, node socket_handle under door: at "
            "(5.1162, 1.1, -0.1327), front faces (0.5, 0, 0.866), up (0, 1, 0)") in text
    assert "node socket_plate: at (4, 1.5, 0.05)" in text


def sdk_text(op: str, **kw) -> str:
    import greenware

    return getattr(greenware, op)(**kw).text()


def matrix(turn) -> np.ndarray:
    x, y, z = np.radians(turn)
    rx = np.array([[1, 0, 0], [0, np.cos(x), -np.sin(x)], [0, np.sin(x), np.cos(x)]])
    ry = np.array([[np.cos(y), 0, np.sin(y)], [0, 1, 0], [-np.sin(y), 0, np.cos(y)]])
    rz = np.array([[np.cos(z), -np.sin(z), 0], [np.sin(z), np.cos(z), 0], [0, 0, 1]])
    return rz @ ry @ rx


def test_turn_deg_is_a_turn_that_gives_the_frame(workspace):
    """Each reported turn, given back as a part's turn=, puts a point on that part in the same place facing the
    same way: also when the frame looks straight up or down, where X and Z turn about one line."""
    from greenware.measure.report import _turn_degrees

    for turn in ([0, 0, 0], [30, 0, 0], [0, 40, 0], [0, 0, 50], [10, 20, 30], [-70, 35, 160], [0, 90, 0],
                 [25, 90, 40], [0, -90, 15], [180, 0, 0], [90, 0, 90]):
        r = matrix(turn)
        assert close(matrix(_turn_degrees(r)), r, 1e-6), (turn, _turn_degrees(r))
    # And through a real build: the same point is reported whichever equal turn the program wrote.
    for i, turn in enumerate(([25, 90, 40], [-70, 35, 160])):
        text = TURNED.replace('"turned"', f'"turned{i}"').replace("turn=(0, 0, 90)", f"turn={tuple(turn)}")
        (workspace / "programs" / f"turned{i}.gw.py").write_text(text, encoding="utf-8")
        bundle = sdk("build", program=f"programs/turned{i}.gw.py")["bundle"]
        grip = {a["name"]: a for a in sdk("measure", bundle=bundle)["attachments"]}["grip"]
        r = matrix(turn)
        assert close(grip["front"], r @ [0, -1, 0]) and close(grip["up"], r @ [0, 0, 1]), (turn, grip)
        assert close(matrix(grip["turn_deg"]), r, 1e-3), (turn, grip["turn_deg"])
        assert close(grip["position_m"], np.array([1, 2, 0.5]) + r @ [0.2, 0, 0.1]), (turn, grip)


def test_a_half_turn_is_180_whichever_way_the_program_wrote_it():
    """A half turn reads 180, never -180, and no number is a negative zero."""
    from greenware.measure.report import _turn_degrees

    for turn, want in (([0, 0, 180], [0, 0, 180]), ([0, 0, -180], [0, 0, 180]), ([180, 0, 0], [180, 0, 0]),
                       ([-180, 0, 0], [180, 0, 0]), ([0, 0, 179.9999], [0, 0, 180]), ([0, 0, -179.9999], [0, 0, 180]),
                       ([0, 90, 180], [0, 90, 180]), ([0, 90, -180], [0, 90, 180]), ([0, 0, -90], [0, 0, -90])):
        found = _turn_degrees(matrix(turn))
        assert found == want, (turn, found)
        assert "-0.0" not in repr(found) and "-180" not in repr(found), (turn, found)
        assert close(matrix(found), matrix(turn), 1e-5), (turn, found)


def test_each_groups_bounds_are_reported_as_worked_by_hand(turned):
    res = three_ways("measure", bundle=turned)
    found = {g["group"]: g for g in res["groups"]}
    assert list(found) == ["base", "arm"]
    for name, want in GROUPS.items():
        assert found[name]["parts"] == want["parts"]
        for key in ("min", "max", "size"):
            assert close(found[name][key], want[key]), (name, key, found[name][key])
    # The whole asset's box, as the report already gave it, holds every group's.
    whole = res["levels"][0]["bounds_m"]
    assert close(whole["min"], np.min([g["min"] for g in res["groups"]], axis=0))
    assert close(whole["max"], np.max([g["max"] for g in res["groups"]], axis=0))


def test_group_bounds_are_level_0s_on_an_asset_with_far_levels(workspace):
    """The potted reeds thin their leaves and drop their pebbles further out. Each group's box is level 0's: it
    matches level 0's own triangles, and for the leaves it differs from the last level's. The pot is worked by
    hand: a cylinder of radius 0.09 and height 0.16 standing on the origin."""
    from greenware.measure.surface import read_surfaces

    built = sdk("build", program="programs/potted.gw.py")
    res = three_ways("measure", bundle=built["bundle"])
    assert res == built["measures"]
    assert len(res["levels"]) > 1
    found = {g["group"]: g for g in res["groups"]}
    assert list(found) == ["pot", "stalk", "leaf", "pebble"]
    assert close(found["pot"]["min"], [-0.09, -0.09, 0], 2e-3) and close(found["pot"]["max"], [0.09, 0.09, 0.16], 2e-3)
    bundle, record, _, near = stored(built["bundle"])
    far = read_surfaces(bundle, len(res["levels"]) - 1, record.parts)[0]

    def box(surfaces, group):
        points = np.concatenate([s.faces.reshape(-1, 3) for i, s in surfaces.items() if record.parts[i].group == group])
        return points.min(axis=0), points.max(axis=0)

    for group, row in found.items():
        lo, hi = box(near, group)
        assert close(row["min"], lo) and close(row["max"], hi), (group, row, lo, hi)
        assert row["parts"] == sum(1 for i in near if record.parts[i].group == group)
        assert row["size"] == [round(b - a, 4) for a, b in zip(row["min"], row["max"])], row  # max less min, exactly
    assert not any(record.parts[i].group == "pebble" for i in far)  # dropped further out, and still reported
    lo, hi = box(far, "leaf")
    assert not (close(found["leaf"]["min"], lo, 1e-3) and close(found["leaf"]["max"], hi, 1e-3)), (found["leaf"], lo, hi)


def test_the_text_answer_names_both_frames(turned, workspace):
    import subprocess

    args = [a for a in cli_args("measure", bundle=turned) if a != "--json"]
    out = subprocess.run(args, capture_output=True, text=True, cwd=workspace, timeout=300).stdout
    assert "attachment points at rest (the asset's frame: metres, Z up, front -Y)" in out
    assert "grip on base (part 0): at (1, 2.2, 0.6), front faces (1, 0, 0), up (0, 0, 1), turn (0, 0, 90) degrees" in out
    assert ("in the GLB's scene (Y up, front +Z), at rest, node socket_grip: at (1, 0.6, -2.2), front faces "
            "(1, 0, 0), up (0, 1, 0)") in out
    assert "base: 1 part, (0.9, 1.8, 0.45) to (1.1, 2.2, 0.55), size 0.2 x 0.4 x 0.1" in out
    assert "warning" not in out and "note:" not in out


def test_a_gap_answer_stays_as_it_was_and_the_build_report_carries_the_same_frames(turned):
    gap = sdk("measure", bundle=turned, gap=["base", "arm"])
    assert "attachments" not in gap and "groups" not in gap and "self_crossing" not in gap
    built = sdk("build", program="programs/turned.gw.py")
    assert built["measures"] == sdk("measure", bundle=turned)
    assert [a["name"] for a in built["measures"]["attachments"]] == ["grip", "tip", "plain"]


MESHES = '''import numpy as np

from greenware import Asset, mesh

CUBE = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=float)
FACES = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6],
         [0, 6, 4], [1, 5, 7], [1, 7, 3]]
PARAMS = {"shift": 0.5, "apart": 0.0}


def build(p):
    a = Asset("meshes")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    # Two unit cubes in one mesh() part. With shift 0.5 the second sits half inside the first.
    both = np.concatenate([CUBE, CUBE + (p.shift, p.shift, p.shift)])
    a.part(mesh(both, FACES + [[i + 8 for i in f] for f in FACES]), group="cubes", material="grey")
    # A band: one flat strip, and a second strip of the same part that passes through it (or stands apart).
    flat = [[-1, -0.2, 3], [1, -0.2, 3], [1, 0.2, 3], [-1, 0.2, 3]]
    wall = [[p.apart, -0.1, 2.5], [p.apart, 0.1, 2.5], [p.apart, 0.1, 3.5], [p.apart, -0.1, 3.5]]
    a.part(mesh(flat + wall, [[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]], two_sided=True), group="band",
           material="grey")
    return a
'''


@pytest.fixture
def meshes(workspace):
    (workspace / "programs" / "meshes.gw.py").write_text(MESHES, encoding="utf-8")
    return workspace


def test_a_mesh_part_that_passes_through_itself_is_named(meshes):
    built = sdk("build", program="programs/meshes.gw.py")
    res = three_ways("measure", bundle=built["bundle"])
    rows = {r["group"]: r for r in res["self_crossing"]}
    assert set(rows) == {"cubes", "band"}
    # The band: the wall meets the flat strip along the line x = 0, z = 3, from y = -0.1 to 0.1. Each strip is two
    # triangles, and each one's diagonal crosses that line at y = 0. So the line is shared out in halves:
    #   row 0, the flat strip's first triangle, holds y from -0.2 to 0;  row 1 holds 0 to 0.2;
    #   row 2, the wall's first triangle, holds y from 0 to 0.1;         row 3 holds -0.1 to 0.
    # Rows 0 and 3 share the stretch from -0.1 to 0, and rows 1 and 2 the stretch from 0 to 0.1: two pairs. Rows 0
    # and 2, and rows 1 and 3, meet only at the point (0, 0, 3), and touching at a point is not passing through.
    # (The candidate counted those too and said 4.) The first pair is rows 0 and 3, and the middle of their
    # stretch is (0, -0.05, 3). The part is not moved, so the place is the same in its own frame.
    band = rows["band"]
    assert band == {"part": 1, "group": "band", "checked": True, "pairs": 2, "triangles": [0, 3],
                    "near_m": [0, -0.05, 3], "near_part_m": [0, -0.05, 3]}, band
    # The cubes are closed, and still cross: the report says so in words.
    cubes = rows["cubes"]
    assert cubes["checked"] and cubes["pairs"] > 0 and res["levels"][0]["closure"]["open"].get("cubes") is None
    assert all(0.5 - 1e-6 <= c <= 1 + 1e-6 for c in cubes["near_m"]), cubes  # inside the shared half cube
    assert cubes["near_part_m"] == cubes["near_m"] and len(cubes["triangles"]) == 2
    # The build report carries the same rows and warns in plain words.
    assert built["measures"]["self_crossing"] == res["self_crossing"]
    warned = [w for w in built["warnings"] if "crosses itself" in w]
    assert len(warned) == 2, built["warnings"]
    assert warned[1] == (
        "part 1 (band) crosses itself: 2 pairs of its triangles pass through each other, the first triangles 0 and "
        "3 (rows of indices, from 0) near (0, -0.05, 3) m in the asset's frame, (0, -0.05, 3) m in the part's own "
        "frame. A closed surface can still do this. Look at the part there, and move the points or the path so "
        "the surface does not pass through itself")
    assert "warning: " + warned[1] in sdk_text("measure", bundle=built["bundle"])


def test_meshes_that_only_touch_or_stand_apart_do_not_warn(meshes):
    for params in ({"shift": 2.0, "apart": 3.0},   # two cubes apart; the wall beyond the strip's end
                   {"shift": 1.0, "apart": 1.0}):  # the cubes meet at one corner; the wall stands on the strip's end
        built = sdk("build", program="programs/meshes.gw.py", params=params)
        assert "self_crossing" not in built["measures"], (params, built["measures"].get("self_crossing"))
        assert not [w for w in built["warnings"] if "cross" in w], built["warnings"]
        assert "self_crossing" not in sdk("measure", bundle=built["bundle"])


ROWS = '''from greenware import Asset, mesh


def build(p):
    a = Asset("rows")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    # A flat strip of three squares along X that share their points, then a wall through the third square.
    points = [[x, y, 0] for x in (0, 1, 2, 3) for y in (-0.5, 0.5)]
    squares = [[2 * k, 2 * k + 2, 2 * k + 3] for k in range(3)], [[2 * k, 2 * k + 3, 2 * k + 1] for k in range(3)]
    indices = [squares[half][k] for k in range(3) for half in (0, 1)]
    points += [[2.5, -0.2, -0.5], [2.5, 0.2, -0.5], [2.5, 0.2, 0.5], [2.5, -0.2, 0.5]]
    indices += [[8, 9, 10], [8, 10, 11]]
    a.part(mesh(points, indices, crease_deg=30, two_sided=True), group="strip", material="grey", at=(3, 4, 5),
           turn=(0, 0, 90))
    a.part(mesh([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 1], [1, 1, -1]], [[0, 1, 2], [0, 3, 4]], two_sided=True),
           group="corner", material="grey", at=(0, 0, 9))
    return a
'''


def test_the_crossing_names_the_authors_rows_and_the_place_in_both_frames(workspace):
    """The rows named are rows of the author's `indices`, from 0, though the points are shared, split at a crease
    and drawn two-sided; and the place is given in the asset's frame and in the part's own. Worked by hand.

    The strip: rows 0 to 5 are three squares along X, two triangles each. The third square spans x from 2 to 3:
    row 4 is (2, -0.5), (3, -0.5), (3, 0.5) and row 5 is (2, -0.5), (3, 0.5), (2, 0.5), so along the line x = 2.5
    row 4 holds y from -0.5 to 0 and row 5 holds 0 to 0.5. The wall stands in the plane x = 2.5, from y = -0.2
    to 0.2: row 6 holds y from 0 to 0.2 on the strip's plane and row 7 holds -0.2 to 0. So rows 4 and 7 share
    the stretch from -0.2 to 0, and rows 5 and 6 the stretch from 0 to 0.2: 2 pairs, the first rows 4 and 7,
    near (2.5, -0.1, 0) in the part's own frame. The part sits at (3, 4, 5) turned 90 degrees about Z, so in
    the asset's frame that is (3, 4, 5) + (0.1, 2.5, 0) = (3.1, 6.5, 5).

    The corner: the reviewer's pair. Two triangles share the corner (0, 0, 0), and the second passes through
    the first along the line from that corner to (0.5, 0.5, 0), whose middle is (0.25, 0.25, 0). One pair."""
    (workspace / "programs" / "rows.gw.py").write_text(ROWS, encoding="utf-8")
    built = sdk("build", program="programs/rows.gw.py")
    res = three_ways("measure", bundle=built["bundle"])
    assert res["self_crossing"] == [
        {"part": 0, "group": "strip", "checked": True, "pairs": 2, "triangles": [4, 7], "near_m": [3.1, 6.5, 5],
         "near_part_m": [2.5, -0.1, 0]},
        {"part": 1, "group": "corner", "checked": True, "pairs": 1, "triangles": [0, 1],
         "near_m": [0.25, 0.25, 9], "near_part_m": [0.25, 0.25, 0]},
    ], res["self_crossing"]
    assert res["self_crossing"] == built["measures"]["self_crossing"]
    strip, corner = [w for w in built["warnings"] if "crosses itself" in w]
    assert ("part 0 (strip) crosses itself: 2 pairs of its triangles pass through each other, the first triangles "
            "4 and 7 (rows of indices, from 0) near (3.1, 6.5, 5) m in the asset's frame, (2.5, -0.1, 0) m in the "
            "part's own frame.") in strip
    assert "part 1 (corner) crosses itself: 1 pair of its triangles passes through each other, the first" in corner


# M1-25's third review: no test gave a crossing mesh() its own at= and turn=, so the step that carries the place out
# of the mesh's own points could be dropped unseen. The reviewer's case `gx2`, worked by hand below.
OWN_PLACE = '''from greenware import Asset, box, hinge, mesh


def build(p):
    a = Asset("ownplace")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    s = 1.0
    square = [(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)]
    blade = [(-s / 2, 0, -0.01), (s / 2, 0, -0.01), (0, 0, s)]
    hold = a.part(box(0.1, 0.1, 0.1), group="gx", material="grey", at=(5, 5, 0), turn=(90, 0, 0))
    a.part(mesh(square + blade, [[0, 1, 2], [0, 2, 3], [4, 5, 6]], two_sided=True, at=(0, 0, 0.5), turn=(0, 0, 90)),
           group="gx2", material="grey", on=hold, moves=hinge("x", (0, 30)))
    return a
'''


def test_a_crossing_in_a_mesh_with_its_own_place_is_carried_out_to_the_part_and_the_asset(workspace):
    """In the mesh's own points: the square lies in z = 0, split along the diagonal from (-1, -1) to (1, 1); the
    blade stands in y = 0 with its foot 1 cm below. The blade meets z = 0 along y = 0 from x = -0.495 to 0.495
    (0.5 less a hundredth of 0.5). Row 0, (-1, -1), (1, -1), (1, 1), holds that line for x from 0 to 0.495, so rows
    0 and 2 cross first, near (0.2475, 0, 0); row 1 holds the rest: 2 pairs.

    The mesh's own at=(0, 0, 0.5) and turn=(0, 0, 90) carry that to the part's frame: a quarter turn about Z
    takes (0.2475, 0, 0) to (0, 0.2475, 0), then up 0.5, so (0, 0.2475, 0.5). The part has no place of its own on
    its parent, which sits at (5, 5, 0) turned a quarter about X: (x, y, z) goes to (x, -z, y), so
    (0, -0.5, 0.2475), then (5, 4.5, 0.2475) in the asset's frame. The hinge is at rest.

    Leaving out the mesh's own place would give (0.2475, 0, 0) in the part's frame and (5.2475, 5, 0) in the
    asset's."""
    (workspace / "programs" / "ownplace.gw.py").write_text(OWN_PLACE, encoding="utf-8")
    built = sdk("build", program="programs/ownplace.gw.py")
    want = {"part": 1, "group": "gx2", "checked": True, "pairs": 2, "triangles": [0, 2]}
    for detail in ("summary", "full"):
        (row,) = three_ways("measure", bundle=built["bundle"], detail=detail)["self_crossing"]
        assert {k: v for k, v in row.items() if k not in ("near_m", "near_part_m")} == want, row
        assert close(row["near_part_m"], [0, 0.2475, 0.5]), row
        assert close(row["near_m"], [5, 4.5, 0.2475]), row
    assert built["measures"]["self_crossing"] == three_ways("measure", bundle=built["bundle"])["self_crossing"]
    (warning,) = [w for w in built["warnings"] if "crosses itself" in w]
    assert "near (5, 4.5, 0.2475) m in the asset's frame, (0, 0.2475, 0.5) m in the part's own frame" in warning


# The reviewer's cases, each one mesh() part of one asset: every case that only touches, and every case that truly
# passes through itself. Each triangle has its own three points, so no case leans on shared points.
CASES = '''import numpy as np

from greenware import Asset, mesh

PARAMS = {"turn_x": 0.0, "turn_y": 0.0, "turn_z": 0.0, "scale": 1.0}
F = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4],
     [1, 5, 7], [1, 7, 3]]


def block(lo, hi):
    corners = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=float)
    return (np.array(lo, dtype=float) + corners * (np.array(hi, dtype=float) - np.array(lo, dtype=float)))[np.array(F)]


def quad(a, b, c, d):
    return np.array([a, b, c, d], dtype=float)[np.array([[0, 1, 2], [0, 2, 3]])]


def sphere(centre, rings=20, around=24, spin=0.0):
    """Poles along X, so two spheres side by side along X touch pole to pole."""
    def at(i, j):
        polar, turn = np.pi * i / rings, 2 * np.pi * j / around + spin
        return np.array(centre) + np.array([np.cos(polar), np.sin(polar) * np.cos(turn), np.sin(polar) * np.sin(turn)])
    tris = []
    for i in range(rings):
        for j in range(around):
            a, b, c, d = at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)
            if i > 0:
                tris.append([a, b, d])
            if i < rings - 1:
                tris.append([b, c, d])
    return np.array(tris)


def mobius(n=40, width=0.4):
    def at(i, s):
        u = 2 * np.pi * i / n
        return np.array([(1 + s * np.cos(u / 2)) * np.cos(u), (1 + s * np.cos(u / 2)) * np.sin(u), s * np.sin(u / 2)])
    tris = []
    for i in range(n):
        a, b, c, d = at(i, -width), at(i, width), at(i + 1, width), at(i + 1, -width)
        tris += [[a, b, c], [a, c, d]]
    return np.array(tris)


def folded(path, y0=0.0, y1=1.0):
    return np.concatenate([quad((x0, y0, z0), (x1, y0, z1), (x1, y1, z1), (x0, y1, z0))
                           for (x0, z0), (x1, z1) in zip(path, path[1:])])


def wall(x, y, z0, z1):
    return quad((x, -y, z0), (x, y, z0), (x, y, z1), (x, -y, z1))


FLAT = quad((-1, -0.2, 3), (1, -0.2, 3), (1, 0.2, 3), (-1, 0.2, 3))
CUBE = block((0, 0, 0), (1, 1, 1))
CASES = {
    # Sound: these only touch.
    "table": np.concatenate([block((0, 0, 0.7), (1.2, 0.8, 0.75))]
                            + [block((x, y, 0), (x + 0.05, y + 0.05, 0.7)) for x in (0.05, 1.1) for y in (0.05, 0.7)]),
    "stairs": np.concatenate([block((0, 0, 0), (1, 1, 0.5)), block((0.5, 0, 0.5), (1.5, 1, 1))]),
    "plinth": np.concatenate([block((0, 0, 0), (2, 2, 0.5)), block((0.75, 0.75, 0.5), (1.25, 1.25, 1.5))]),
    "side_by_side": np.concatenate([CUBE, block((1, 0.5, 0), (2, 1.5, 1))]),
    "ell": np.concatenate([block((0, 0, 0), (1, 0.1, 1)), block((0, 0.1, 0), (0.1, 1, 1))]),
    "shelf": np.concatenate([block((0, 0, 0), (0.05, 0.3, 1)), block((0.95, 0, 0), (1, 0.3, 1)),
                             block((0.05, 0, 0.5), (0.95, 0.3, 0.55))]),
    "flush_overhang": np.concatenate([CUBE, block((0.5, 0.5, 1), (1.5, 1.5, 2))]),
    "fin_on_ridge": np.concatenate([np.array([[(-1, 0, 1), (1, 0, 1), (0, 0, 2)]], dtype=float),
                                    quad((0, -1, 1), (1.5, -1, 0), (1.5, 1, 0), (0, 1, 1)),
                                    quad((0, 1, 1), (-1.5, 1, 0), (-1.5, -1, 0), (0, -1, 1))]),
    "wall_on_strip": np.concatenate([FLAT, wall(0, 0.1, 3, 3.5)]),
    "wall_at_rim": np.concatenate([FLAT, wall(1, 0.1, 2.5, 3.5)]),
    "cubes_corner": np.concatenate([CUBE, block((1, 1, 1), (2, 2, 2))]),
    "cubes_edge": np.concatenate([CUBE, block((1, 1, 0), (2, 2, 1))]),
    "cubes_face": np.concatenate([CUBE, block((1, 0, 0), (2, 1, 1))]),
    "mobius": mobius(),
    "twice": np.concatenate([FLAT[:1], FLAT[:1], FLAT[1:]]),
    "sphere": sphere((0, 0, 0)),
    "spheres_touch": np.concatenate([sphere((0, 0, 0)), sphere((2, 0, 0), spin=np.pi / 24)]),
    # These pass through themselves.
    "cubes_half": np.concatenate([CUBE, block((0.5, 0.5, 0.5), (1.5, 1.5, 1.5))]),
    "folded": folded([(0, 0), (2, 0), (1, 1), (1, -1)]),
    "wall_through": np.concatenate([FLAT, wall(0, 0.5, 2.5, 3.5)]),
    "spheres_through": np.concatenate([sphere((0, 0, 0)), sphere((1, 0, 0.3), spin=0.1)]),
    "shared_corner": np.array([[(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 0, 0), (1, 1, 1), (1, 1, -1)]], dtype=float),
}


def build(p):
    a = Asset("cases")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    for i, (name, tris) in enumerate(CASES.items()):
        points = tris.reshape(-1, 3) * p.scale
        a.part(mesh(points, np.arange(len(points)).reshape(-1, 3), two_sided=True), group=name, material="grey",
               at=(6 * (i % 5), 6 * (i // 5), 0), turn=(p.turn_x, p.turn_y, p.turn_z))
    return a
'''
SOUND = ["table", "stairs", "plinth", "side_by_side", "ell", "shelf", "flush_overhang", "fin_on_ridge",
         "wall_on_strip", "wall_at_rim", "cubes_corner", "cubes_edge", "cubes_face", "mobius", "twice", "sphere",
         "spheres_touch"]
THROUGH = ["cubes_half", "folded", "wall_through", "spheres_through", "shared_corner"]


@pytest.mark.parametrize("params", [
    {},
    {"turn_x": 17.0, "turn_y": 31.0, "turn_z": 53.0},
    {"turn_z": 30.0},
    {"scale": 1 / 3},
    {"scale": 1 / 3, "turn_x": 17.0, "turn_y": 31.0, "turn_z": 53.0},
], ids=["plain", "turned_17_31_53", "turned_0_0_30", "scaled_a_third", "scaled_and_turned"])
def test_parts_that_only_touch_are_clean_and_parts_that_pass_through_themselves_warn(workspace, params):
    """Real builds of the reviewer's cases, as they are, turned, and scaled. A turn leaves a point that sat on a
    plane a hair off it once the GLB holds it in 32 bits: touching must still read as touching. Sound: a table
    on four legs, stairs, a plinth, two boxes side by side, an L of two planks, a shelf between two sides, two
    cubes flush and overhanging, a fin on a roof ridge, a wall standing on a strip and one meeting its end rim,
    cubes meeting at a corner, along an edge and on a face, a Möbius band, a face given twice, a sphere, two
    spheres touching. Through themselves: two cubes half inside each other, a strip folded through itself, a
    wall through a narrower strip, two spheres through each other, two triangles crossing from a shared corner."""
    from greenware.measure.report import crossings

    (workspace / "programs" / "cases.gw.py").write_text(CASES, encoding="utf-8")
    built = sdk("build", program="programs/cases.gw.py", params=params)
    rows = built["measures"].get("self_crossing", [])
    assert all(r["checked"] for r in rows), rows
    assert [r["group"] for r in rows] == THROUGH, [(r["group"], r["pairs"]) for r in rows if r["group"] in SOUND]
    warned = [w for w in built["warnings"] if "cross" in w]
    assert len(warned) == len(THROUGH) and all(f"({name}) crosses itself" in w for name, w in zip(THROUGH, warned))
    pairs = {r["group"]: r["pairs"] for r in rows}
    assert pairs["shared_corner"] == 1 and pairs["folded"] == 2 and pairs["wall_through"] == 2, pairs
    assert sdk("measure", bundle=built["bundle"]) == built["measures"]
    # The check runs in every build: on these 22 small parts together it takes well under five seconds.
    _, record, worlds, surfaces = stored(built["bundle"])
    assert len(surfaces) == len(SOUND) + len(THROUGH)
    start = time.perf_counter()
    again = crossings(surfaces, record.parts, worlds)
    assert time.perf_counter() - start < 5.0
    assert again == rows


def test_parts_that_are_not_mesh_are_not_checked():
    """Only a mesh() part is checked: its author gave the triangles. The same surface, a wall through a strip, is
    named when its part is a mesh() and passed over when it is a box, a loft or anything else the tool draws."""
    from greenware.measure.report import crossings
    from greenware.measure.surface import Surface

    def quad(a, b, c, d):
        return np.array([a, b, c, d], dtype=float)[np.array([[0, 1, 2], [0, 2, 3]])]

    faces = np.concatenate([quad((-1, -0.2, 3), (1, -0.2, 3), (1, 0.2, 3), (-1, 0.2, 3)),
                            quad((0, -0.5, 2.5), (0, 0.5, 2.5), (0, 0.5, 3.5), (0, -0.5, 3.5))])
    surfaces = {i: Surface(faces.copy(), np.zeros((len(faces), 3, 2))) for i in range(4)}
    parts = [SimpleNamespace(group=kind, shape=SimpleNamespace(kind=kind)) for kind in ("box", "mesh", "loft", "sweep")]
    rows = crossings(surfaces, parts, [np.eye(4)] * 4)
    assert [r["part"] for r in rows] == [1] and rows[0]["group"] == "mesh" and rows[0]["pairs"] == 2, rows


def test_a_part_over_the_cap_is_noted_as_not_checked_and_build_does_not_warn(meshes, monkeypatch):
    """With the cap lowered to nothing, both parts of the crossing fixture are too large to check. Each keeps a
    row that says so and that it is not a fault, and the build does not warn: an author cannot clear this."""
    from greenware.measure import surface
    from greenware.measure.report import NOT_CHECKED

    monkeypatch.setattr(surface, "CROSSING_PAIRS", 0)
    built = sdk("build", program="programs/meshes.gw.py")
    assert built["measures"]["self_crossing"] == [
        {"part": 0, "group": "cubes", "checked": False, "triangle_count": 24, "note": NOT_CHECKED},
        {"part": 1, "group": "band", "checked": False, "triangle_count": 4, "note": NOT_CHECKED},
    ]
    assert "not a fault" in NOT_CHECKED and "too large to check" in NOT_CHECKED
    assert not [w for w in built["warnings"] if "cross" in w or "checked" in w], built["warnings"]
    assert sdk("measure", bundle=built["bundle"]) == built["measures"]
    text = sdk_text("measure", bundle=built["bundle"])
    assert ("note: part 1 (band) was not checked for crossing itself: it is too large to compare, with 4 triangles "
            "and too many of them close together. This is a note, not a fault") in text
    assert "warning" not in text


def cards(rng, count: int, radius: float, side: float) -> np.ndarray:
    """Square cards at random turns, two triangles each, their centres in a ball: a clump of leaves."""
    centre = rng.normal(size=(count, 3))
    centre *= radius * rng.uniform(0, 1, (count, 1)) ** (1 / 3) / np.linalg.norm(centre, axis=1)[:, None]
    u = rng.normal(size=(count, 3))
    u /= np.linalg.norm(u, axis=1)[:, None]
    w = np.cross(u, rng.normal(size=(count, 3)))
    w /= np.linalg.norm(w, axis=1)[:, None]
    q = [centre + side / 2 * (a * u + b * w) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    return np.concatenate([np.stack([q[0], q[1], q[2]], axis=1), np.stack([q[0], q[2], q[3]], axis=1)])


def test_where_the_cap_sits():
    """The cap is far above an ordinary mesh. A clean mesh at mesh()'s limit of triangles has room, at the 90
    pairs for each triangle that the densest clean mesh measured has. A thick clump of leaf cards is compared.
    A heap of thousands of triangles that all lie through each other is over the cap, and is answered at once."""
    from greenware.measure import surface
    from greenware.record.limits import LIMITS

    assert surface.CROSSING_PAIRS >= 100 * LIMITS["mesh_triangles"]
    assert surface.CROSSING_EACH >= 10 * 90
    rng = np.random.default_rng(0)
    clump = cards(rng, 1500, 0.3, 0.1)  # 1,500 cards of 10 cm in a ball 60 cm across
    found = surface.self_crossings(surface.Surface(clump, np.zeros((len(clump), 3, 2))))
    assert found["checked"] and found["pairs"] > 1000, found
    heap = rng.uniform(-1, 1, (6000, 3, 3))
    start = time.perf_counter()
    found = surface.self_crossings(surface.Surface(heap, np.zeros((6000, 3, 2))))
    assert found == {"checked": False, "triangle_count": 6000}
    assert time.perf_counter() - start < 2.0
    # A small heap is still compared, and its crossings counted.
    small = surface.self_crossings(surface.Surface(heap[:300], np.zeros((300, 3, 2))))
    assert small["checked"] and small["pairs"] > 1000, small


def test_the_grid_finds_every_pair_that_crosses(monkeypatch):
    """The check sorts triangles into grids so that it need not compare every pair. Here it is run both ways,
    with the grid and with every pair of triangles compared, and the answers are the same: on a heap, on
    triangles whose sizes span a thousandfold, on a clump of cards, and on bumpy ground with two huge triangles
    through it."""
    from greenware.measure import surface

    def every_pair(grid):
        first, second = np.triu_indices(len(grid.lo[0]), 1)
        for cut in range(0, len(first), 200_000):
            yield first[cut:cut + 200_000], second[cut:cut + 200_000]

    rng = np.random.default_rng(3)
    x, y = np.meshgrid(np.linspace(0, 10, 21), np.linspace(0, 10, 21), indexing="ij")
    p = np.stack([x, y, 0.3 * np.sin(3 * x) * np.cos(2 * y)], axis=-1)
    a, b, c, d = p[:-1, :-1], p[1:, :-1], p[1:, 1:], p[:-1, 1:]
    ground = np.concatenate([np.stack([a, b, c], axis=2).reshape(-1, 3, 3), np.stack([a, c, d], axis=2).reshape(-1, 3, 3)])
    huge = np.array([[(-5, -5, -4), (15, 15, 6), (15, -5, -4)], [(-5, -5, 0.1), (15, -5, 0.1), (15, 15, 0.1)]], dtype=float)
    mixed = rng.uniform(-1, 1, (600, 1, 3)) + 2.0 ** rng.uniform(-10, 0, (600, 1, 1)) * rng.uniform(-1, 1, (600, 3, 3))
    soups = {"heap": rng.uniform(-1, 1, (300, 3, 3)), "mixed sizes": mixed, "clump": cards(rng, 400, 0.3, 0.1),
             "ground and huge": np.concatenate([ground, huge])}
    for name, soup in soups.items():
        faces = soup.astype(np.float32).astype(np.float64)
        with_grid = surface.self_crossings(surface.Surface(faces, np.zeros((len(faces), 3, 2))))
        with monkeypatch.context() as patch:
            patch.setattr(surface._Grid, "pairs", every_pair)
            with_all = surface.self_crossings(surface.Surface(faces, np.zeros((len(faces), 3, 2))))
        assert with_grid["checked"] and with_grid["pairs"] > 50, (name, with_grid)
        assert with_grid["pairs"] == with_all["pairs"] and with_grid["triangles"] == with_all["triangles"], name
        assert close(with_grid["near"], with_all["near"], 1e-9), name


BALL = '''import numpy as np

from greenware import Asset, mesh

PARAMS = {"rings": 160, "around": 314}


def build(p):
    rings, around = int(p.rings), int(p.around)
    polar = np.pi * np.arange(1, rings) / rings
    turn = 2 * np.pi * np.arange(around) / around
    ring = np.stack([np.outer(np.sin(polar), np.cos(turn)), np.outer(np.sin(polar), np.sin(turn)),
                     np.outer(np.cos(polar), np.ones(around))], axis=-1).reshape(-1, 3)
    points = np.concatenate([[[0.0, 0.0, 1.0]], ring, [[0.0, 0.0, -1.0]]])
    last = len(points) - 1
    step = (np.arange(around) + 1) % around
    faces = [[0, 1 + j, 1 + step[j]] for j in range(around)]
    for i in range(rings - 2):
        top, low = 1 + i * around, 1 + (i + 1) * around
        for j in range(around):
            faces += [[top + j, low + j, low + step[j]], [top + j, low + step[j], top + step[j]]]
    faces += [[last, last - around + step[j], last - around + j] for j in range(around)]
    a = Asset("ball")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    a.part(mesh(points, faces), group="ball", material="grey", at=(0.3, 0.2, 1.5), turn=(17, 31, 53))
    return a
'''
BALL_SECONDS = 10.0  # measured: 1 to 2.5 s in the original measurement
BALL_MEGABYTES = 150.0  # measured: about 50


def test_a_clean_mesh_of_100_000_triangles_is_checked_in_seconds_and_bounded_memory(workspace):
    """A closed sphere of 99,852 triangles as one mesh() part, moved and turned, built for real. The candidate
    gave up at about 13,000 triangles. The check compares it, finds it clean, and stays inside a stated time
    and a stated peak of memory."""
    from greenware.measure import surface
    from greenware.measure.report import crossings

    (workspace / "programs" / "ball.gw.py").write_text(BALL, encoding="utf-8")
    built = sdk("build", program="programs/ball.gw.py")
    assert built["levels"][0]["triangles"] == 99_852 and built["measures"]["levels"][0]["closure"]["closed"] == 1
    assert "self_crossing" not in built["measures"]  # checked and clean: a part not checked would keep a row
    assert not [w for w in built["warnings"] if "cross" in w or "checked" in w], built["warnings"]
    _, record, worlds, surfaces = stored(built["bundle"])
    (ball,) = surfaces.values()
    assert len(ball.faces) == 99_852
    start = time.perf_counter()
    assert crossings(surfaces, record.parts, worlds) == []
    seconds = time.perf_counter() - start
    assert seconds < BALL_SECONDS, f"{seconds:.1f} s"
    tracemalloc.start()
    try:
        assert surface.self_crossings(ball) is None
        peak = tracemalloc.get_traced_memory()[1] / 1e6
    finally:
        tracemalloc.stop()
    assert peak < BALL_MEGABYTES, f"{peak:.0f} MB"
    # It was compared, not passed over: its pairs are counted, and they are under a quarter of what the cap allows.
    grid = surface._Grid(ball.faces.min(axis=1), ball.faces.max(axis=1))
    assert len(ball.faces) < grid.candidates < surface.CROSSING_EACH * len(ball.faces) / 4


MANY = '''from greenware import Asset, box


def build(p):
    a = Asset("many")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    for i in range(160):
        group = ("cabinet_door_panel_with_a_long_descriptive_name_" + "x" * 50)[:48] + f"{i:02d}"
        point = ("handle_mount_point_with_a_long_descriptive_name_" + "x" * 50)[:48] + f"{i:02d}"
        part = a.part(box(0.1 + 0.0137 * i, 0.1234, 0.0567), group=group, material="grey",
                      at=(0.2371 * i, 0.0413 * i - 0.731, 0.05 + 0.0173 * i), turn=(7.3 * i, 11.7 * i, 13.1 * i))
        a.attach(point, on=part, at=(0.0123, -0.0456, 0.0789))
    return a
'''
REPORT_BUDGET = 32_000  # the build report's, as tests/test_contract.py counts it: the MCP text's characters


def test_the_build_report_stays_inside_its_limit_for_the_worst_case(workspace):
    """160 groups and 160 attachment points with 50-character names, each moved and turned by uneven amounts,
    so every number is long. The summary's two lists are cut by size, not by count: the build report and the
    measure answer both stay inside 32,000 characters as MCP text, and each list says how many it left out.
    detail="full" lists every one, with every field (its size has no cap)."""
    from greenware.measure.report import ATTACHMENT_CHARS

    (workspace / "programs" / "many.gw.py").write_text(MANY, encoding="utf-8")
    report = mcp_text("build", program="programs/many.gw.py")
    assert len(report) <= REPORT_BUDGET, f"a {len(report):,}-character build report"
    built = json.loads(report)
    answer = mcp_text("measure", bundle=built["bundle"])
    assert len(answer) <= REPORT_BUDGET, f"a {len(answer):,}-character measure answer"
    res = three_ways("measure", bundle=built["bundle"])
    assert res == built["measures"] == json.loads(answer)
    points, groups = res["attachments"], res["groups"]
    assert 1 <= len(points) < 160 and res["attachments_not_shown"] == 160 - len(points)
    assert 1 <= len(groups) < 160 and res["groups_not_shown"] == 160 - len(groups)
    assert all(len(a["name"]) == 50 and len(g["group"]) == 50 for a in points for g in groups)
    assert not any(key in a for a in points for key in LEFT_OUT)

    def chars(rows) -> int:
        return sum(len(json.dumps(row, separators=(",", ":"))) + 1 for row in rows)

    # The shares come first, and the room they leave goes to the lists past them, so a cut report runs to near the
    # limit (MS-15 review, 12 December 2026): no row here is 1,000 characters long.
    assert chars(points) >= ATTACHMENT_CHARS and len(report) > REPORT_BUDGET - 1_000, (chars(points), len(report))
    full = sdk("measure", bundle=built["bundle"], detail="full")
    assert len(full["attachments"]) == 160 and len(full["groups"]) == 160
    assert "groups_not_shown" not in full and "attachments_not_shown" not in full
    assert all(a["node"] == "socket_" + a["name"] and "right" in a for a in full["attachments"])
    # The first rows shown are the full measure's first rows, in order.
    assert points == [{k: v for k, v in a.items() if k not in LEFT_OUT} for a in full["attachments"][:len(points)]]
    assert groups == full["groups"][:len(groups)]
    text = sdk_text("measure", bundle=built["bundle"])
    assert f"and {160 - len(points)} more attachment points: ask with detail full" in text
    assert f"and {160 - len(groups)} more groups: ask with detail full" in text


CROSSERS = '''import numpy as np

from greenware import Asset, box, mesh

PARAMS = {"count": 10.0, "fans": 0.0, "unknown": 0.0}


def build(p):
    a = Asset("crossers")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    turn = 2 * np.pi * np.arange(4096) / 4096
    rim = np.stack([0.5 * np.cos(turn), 0.5 * np.sin(turn), np.zeros(4096)], axis=1)
    for i in range(int(p.fans)):
        # A fan of 4,096 blades round one centre: each blade lies close to every other.
        rows = [[0, 1 + j, 1 + (j + 1) % 4096] for j in range(4096)]
        group = ("fan_of_many_blades_with_a_long_descriptive_name_" + "x" * 60)[:56] + f"{i:04d}"
        a.part(mesh(np.concatenate([[[0.0, 0.0, 0.0]], rim]), rows), group=group, material="grey",
               at=(0, 0, -3.0 - i))
    for i in range(int(p.count)):
        strip = [(-1, -0.2, 0), (1, -0.2, 0), (1, 0.2, 0), (-1, 0.2, 0)]
        wall = [(0.013, -0.5, -0.5), (0.013, 0.5, -0.5), (0.013, 0.5, 0.5), (0.013, -0.5, 0.5)]
        group = (f"g{i:02d}_" + "roof_panel_with_a_long_descriptive_name_" * 2)[:60]
        part = a.part(mesh(np.array(strip + wall) * 1.37, [[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]],
                           two_sided=True), group=group, material="grey", at=(3.1 * i + 0.123, 1.7 * i - 0.456, 0.789),
                      turn=(7.3 * i, 11.1 * i, 23.7 * i))
    for i in range(int(p.unknown)):  # boxes, cheap to build, whose material is not declared: one warning each
        name = (f"u{i:03d}_" + "an_undeclared_material_with_a_long_descriptive_name_" * 2)[:64]
        a.part(box(0.1, 0.1, 0.1), group=name, material=name, at=(0.3 * i, -9.0, 0))
    return a
'''


def cli_text(op: str, **kw) -> str:
    """One operation's --json answer from the command line, as it prints it."""
    import subprocess

    done = subprocess.run(cli_args(op, **kw), capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout.rstrip("\n")


@pytest.mark.parametrize("count", [40, 120])
def test_many_parts_that_cross_themselves_keep_the_build_report_inside_its_limit(workspace, count):
    """Forty crossing parts, and a worse case, 120 (at 32,000 characters the review's ten fit whole). The crossing
    rows are cut by size like the other lists, and always keep the first, so the build still warns: its warnings name the parts shown, and
    one more line says how many more cross and how to see them. The whole default build report and the default
    measure stay inside 32,000 characters on the SDK, the command line and MCP. The full measure lists every one."""
    (workspace / "programs" / "crossers.gw.py").write_text(CROSSERS, encoding="utf-8")
    params = {"count": count}
    report = mcp_text("build", program="programs/crossers.gw.py", params=params)
    built = json.loads(report)
    answers = {
        "build, MCP": report,
        "build, command line": cli_text("build", program="programs/crossers.gw.py", params=params),
        "build, SDK": __import__("greenware").build(program="programs/crossers.gw.py", params=params).model_dump_json(),
        "measure, MCP": mcp_text("measure", bundle=built["bundle"]),
        "measure, command line": cli_text("measure", bundle=built["bundle"]),
        "measure, SDK": __import__("greenware").measure(bundle=built["bundle"]).model_dump_json(),
    }
    for way, text in answers.items():
        assert len(text) <= REPORT_BUDGET, f"{way}: {len(text):,} characters"
    res = three_ways("measure", bundle=built["bundle"])
    assert res == built["measures"]
    rows = res["self_crossing"]
    assert 1 <= len(rows) < count and all(r["checked"] for r in rows)
    assert res["self_crossing_not_shown"] == count - len(rows) and "not_checked_not_shown" not in res
    full = sdk("measure", bundle=built["bundle"], detail="full")
    assert len(full["self_crossing"]) == count and "self_crossing_not_shown" not in full
    assert rows == full["self_crossing"][:len(rows)]  # the first rows shown are the full measure's first rows
    warned = [w for w in built["warnings"] if "cross" in w]
    assert len(warned) == len(rows) + 1, built["warnings"]
    more = count - len(rows)
    assert warned[-1] == (f"and {more} more mesh() parts cross themselves ({count} in all) that this summary leaves "
                          "out. See each one with measure(bundle, detail=\"full\")")
    assert "warning: " + warned[-1] in sdk_text("measure", bundle=built["bundle"])


def test_parts_not_checked_never_crowd_out_the_warning(workspace):
    """Parts too large to check, built first, and then one part that crosses itself. The part that crosses comes
    first in the rows, so the summary keeps it and the build warns; the notes it left out are counted. At 32,000
    characters six notes fit whole, so 24 are built, and 240 warnings of parts with undeclared materials, cheap to
    build, fill the report past its whole fit and take the room left after the shares: the notes are cut to theirs."""
    (workspace / "programs" / "crossers.gw.py").write_text(CROSSERS, encoding="utf-8")
    built = sdk("build", program="programs/crossers.gw.py", params={"count": 1, "fans": 24, "unknown": 240})
    res = built["measures"]
    rows = res["self_crossing"]
    assert rows[0]["checked"] and rows[0]["part"] == 24 and rows[0]["group"].startswith("g00_"), rows[0]
    assert not any(r["checked"] for r in rows[1:]) and 1 <= len(rows) - 1 < 24, rows
    assert res["not_checked_not_shown"] == 24 - (len(rows) - 1) and "self_crossing_not_shown" not in res
    assert len([w for w in built["warnings"] if "crosses itself" in w]) == 1, built["warnings"]
    full = sdk("measure", bundle=built["bundle"], detail="full")
    assert [r["part"] for r in full["self_crossing"]] == [24, *range(24)]
    text = sdk_text("measure", bundle=built["bundle"])
    more = res["not_checked_not_shown"]
    assert f"note: and {more} more mesh() part{'s' if more != 1 else ''} not checked for crossing itself" in text


POKE = '''from greenware import Asset, mesh

PARAMS = {"depth": 8e-5, "size": 1.0, "x": 0.0, "y": 0.0, "z": 0.0, "turn": 0.0}


def build(p):
    s = p.size
    # A flat square 2 s across, as two triangles split along the diagonal from (-s, -s) to (s, s), and an upright
    # blade in the plane y = 0 whose foot pokes `depth` below the square.
    square = [(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)]
    blade = [(-s / 2, 0, -p.depth), (s / 2, 0, -p.depth), (0, 0, s)]
    a = Asset("poke")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    a.part(mesh(square + blade, [[0, 1, 2], [0, 2, 3], [4, 5, 6]], two_sided=True), group="poke", material="grey",
           at=(p.x, p.y, p.z), turn=(17 * p.turn, 31 * p.turn, 53 * p.turn))
    return a
'''
FAR = {"x": 4000.0, "y": -3000.0, "z": 900.0, "turn": 1.0}


def test_a_shallow_crossing_is_named_and_the_answer_does_not_change_far_from_the_origin(workspace):
    """How deep a crossing must be to be named: deeper than a hundred-thousandth of the part's size, and than a
    micrometre. The blade's foot pokes through the square; the line the two planes share runs along y = 0, and
    the diagonal of the square cuts it at x = 0, so the blade (row 2) crosses row 0 from x = 0 to about s/2 and
    row 1 from about -s/2 to 0: 2 pairs, the first rows 0 and 2, near (s/4, 0, 0) in the part's own frame.

    - On a 2 m part, a poke of 0.08 mm is four times the tolerance (0.02 mm): named.
    - On a 2 cm part, a poke of 20 micrometres is twenty times the micrometre floor: named.
    - A poke of 0.01 mm on a 2 m part is under the tolerance: it reads as touching.
    The part is checked in its own frame, from the points its author gave, so the same part moved 5 km and turned
    gives the same answer: the place in the asset's frame moves with it."""
    (workspace / "programs" / "poke.gw.py").write_text(POKE, encoding="utf-8")

    def crossing(**params):
        built = sdk("build", program="programs/poke.gw.py", params=params)
        rows = built["measures"].get("self_crossing", [])
        assert len(rows) <= 1, rows
        return rows[0] if rows else None

    for size, depth in ((1.0, 8e-5), (0.01, 2e-5)):
        here = crossing(size=size, depth=depth)
        assert here == {"part": 0, "group": "poke", "checked": True, "pairs": 2, "triangles": [0, 2],
                        "near_m": [round(size / 4, 4), 0, 0], "near_part_m": [round(size / 4, 4), 0, 0]}, (size, here)
        far = crossing(size=size, depth=depth, **FAR)
        assert {k: v for k, v in far.items() if k != "near_m"} == {k: v for k, v in here.items() if k != "near_m"}
        want = np.array([FAR["x"], FAR["y"], FAR["z"]]) + matrix([17, 31, 53]) @ [size / 4, 0, 0]
        assert close(far["near_m"], want), (size, far)
    assert crossing(size=1.0, depth=1e-5) is None
    assert crossing(size=1.0, depth=1e-5, **FAR) is None


def test_a_thin_panel_at_a_sheets_rim_does_not_read_as_crossing_at_any_turn():
    """A wall 1 mm or 1 cm wide standing in the plane of a strip's end rim, through the strip's plane: it only
    touches the strip, along the rim. Turned at random and placed away from the origin, then rounded to the 32-bit
    points mesh() stores. A narrow wall's plane tilts by the points' rounding over its width, so the strip's rim
    corners, half a metre along it, read a hair off it. The check allows for that, and none of 600 turns warns."""
    from greenware.measure import surface

    def quad(a, b, c, d):
        return np.array([a, b, c, d], dtype=float)[np.array([[0, 1, 2], [0, 2, 3]])]

    rng = np.random.default_rng(7)
    strip = quad((-1, -0.2, 0), (1, -0.2, 0), (1, 0.2, 0), (-1, 0.2, 0))
    for width in (0.001, 0.01):
        wall = quad((1, -width / 2, -0.5), (1, width / 2, -0.5), (1, width / 2, 0.5), (1, -width / 2, 0.5))
        faces = np.concatenate([strip, wall])
        for offset in ((0.0, 0.0, 0.0), (40.0, -30.0, 9.0), (300.0, 200.0, -100.0)):
            warned = 0
            for _ in range(100):
                turn, _ = np.linalg.qr(rng.normal(size=(3, 3)))
                turned = (faces @ turn.T + offset).astype(np.float32).astype(np.float64)
                warned += surface.self_crossings(surface.Surface(turned, np.zeros((4, 3, 2)))) is not None
            assert warned == 0, (width, offset, warned)


def test_places_are_printed_to_the_tenth_of_a_millimetre_the_answer_holds(workspace):
    """The text gives each place to four decimals of a metre, as the JSON holds it, without zeros after the last
    digit that counts: a point stored as (4000.1334, -3000.5478, 900.93) reads so, not (4000.13, -3000.55, 900.93).
    No number reads as a negative zero."""
    from greenware.measure.report import number

    assert [number(x) for x in (4000.1334, -3000.5478, 900.93, 2.2, 0.0, -0.0, -0.00004, 1e-5, -1.0)] == \
        ["4000.1334", "-3000.5478", "900.93", "2.2", "0", "0", "0", "0", "-1"]
    (workspace / "programs" / "farpt.gw.py").write_text('''from greenware import Asset, box


def build(p):
    a = Asset("farpt")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    q = a.part(box(0.25, 0.25, 0.25), group="post", material="grey", at=(4000.1234, -3000.5678, 900.9))
    a.attach("tip", on=q, at=(0.01, 0.02, 0.03))
    return a
''', encoding="utf-8")
    bundle = sdk("build", program="programs/farpt.gw.py")["bundle"]
    res = sdk("measure", bundle=bundle)
    text = sdk_text("measure", bundle=bundle)
    assert res["attachments"][0]["position_m"] == [4000.1334, -3000.5478, 900.93]
    assert "tip on post (part 0): at (4000.1334, -3000.5478, 900.93), front faces (0, -1, 0)" in text
    (post,) = res["groups"]
    assert (f"post: 1 part, ({', '.join(f'{x:.4f}'.rstrip('0').rstrip('.') for x in post['min'])}) to "
            f"({', '.join(f'{x:.4f}'.rstrip('0').rstrip('.') for x in post['max'])})") in text, text
    assert "-0," not in text and "-0)" not in text and "(-0" not in text


COLUMN = '''import numpy as np

from greenware import Asset, mesh

PARAMS = {"around": 2048.0, "parts": 1.0}


def build(p):
    n, k = int(p.around), int(p.parts)
    a = Asset("column")
    a.material("stone", base_color=(0.7, 0.7, 0.65))
    # A column 2 m tall with one ring of n segments around: 2n long thin triangles, side by side. With parts > 1
    # the same column is built as k mesh() parts, each a k-th of the way round.
    for part in range(k):
        turn = 2 * np.pi * np.arange(part * n // k, (part + 1) * n // k + 1) / n
        ring = np.stack([0.2 * np.cos(turn), 0.2 * np.sin(turn), np.zeros(len(turn))], axis=1)
        m = len(turn)
        rows = [[j, j + 1, m + j + 1] for j in range(m - 1)] + [[j, m + j + 1, m + j] for j in range(m - 1)]
        a.part(mesh(np.concatenate([ring, ring + (0, 0, 2.0)]), rows), group=f"column{part}", material="stone")
    return a
'''


def test_a_part_not_checked_says_why_and_its_next_step_gets_it_checked(workspace):
    """A column of 2,048 long thin triangles side by side, around. Each lies close to every other, so the part is
    not checked, and the note says why and what to do. Doing it works: the same column built as two mesh() parts,
    or with half the segments, is checked (and is clean, so it keeps no row)."""
    (workspace / "programs" / "column.gw.py").write_text(COLUMN, encoding="utf-8")
    built = sdk("build", program="programs/column.gw.py")
    (row,) = built["measures"]["self_crossing"]
    assert row["checked"] is False and row["triangle_count"] == 4096, row
    assert "build it as several smaller mesh() parts, or with fewer triangles" in row["note"]
    text = sdk_text("measure", bundle=built["bundle"])
    assert ("This is a note, not a fault. Long thin triangles side by side, or many triangles in one place, each "
            "lie close to too many others to compare in time. To have it checked, build it as several smaller "
            "mesh() parts, or with fewer triangles: each part is checked on its own, though not against the "
            "others") in text
    for params in ({"parts": 2}, {"around": 1024}):
        again = sdk("build", program="programs/column.gw.py", params=params)
        assert again["levels"][0]["triangles"] == (4096 if "parts" in params else 2048), params
        assert "self_crossing" not in again["measures"], (params, again["measures"].get("self_crossing"))
        assert not [w for w in again["warnings"] if "cross" in w or "checked" in w], again["warnings"]


def test_the_full_measure_says_its_size(turned, workspace):
    """The full measure has no size limit. Its JSON leads
    with `size`: `characters`, the length of that JSON answer, and `rows`, the entries its lists hold. Its text's
    first line gives the text's own characters and lines. The summary does neither: it is held to 8 KB.

    Rows on the turned fixture, counted by hand: one level, the closure of its two parts, no flush faces, no
    targets, no crossing parts, two groups and three attachment points: 1 + 2 + 2 + 3 = 8."""
    import os
    import subprocess

    full = sdk("measure", bundle=turned, detail="full")
    assert list(full)[0] == "size" and full["size"]["rows"] == 8, full["size"]
    for text in (mcp_text("measure", bundle=turned, detail="full"), cli_text("measure", bundle=turned, detail="full")):
        assert json.loads(text)["size"] == full["size"] and len(text) == full["size"]["characters"]
    args = [a for a in cli_args("measure", bundle=turned, detail="full") if a != "--json"]
    # The text holds a raised 2 (square metres). Read it in the encoding the command is told to write, whatever
    # this console's own is: a console that sets PYTHONIOENCODING would have the two disagree by a character.
    out = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", cwd=workspace, timeout=300,
                         env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout.rstrip("\n")
    first = out.splitlines()[0]
    assert first == (f"turned, the full measure: {len(out):,} characters in {len(out.splitlines()):,} lines "
                     f"({full['size']['characters']:,} characters as JSON, 8 rows)"), first
    assert "size" not in sdk("measure", bundle=turned)
    assert sdk_text("measure", bundle=turned).splitlines()[0] == "turned"


def test_the_refine_skills_worked_example_reads_as_it_says(workspace):
    """The refine skill's worked example builds (scripts/check_skills.py builds it too), and each line it quotes
    from the measure answer is in the answer."""
    import re

    skill = Path(__file__).resolve().parents[1] / "src" / "greenware" / "guide" / "skills" / "greenware-refine-asset"
    text = (skill / "SKILL.md").read_text(encoding="utf-8")
    example = text[text.index("## Worked example"):]
    program = re.search(r"```python\n(.*?)```", example, re.S).group(1)
    (workspace / "programs" / "lamp_shelf.gw.py").write_text(program, encoding="utf-8")
    built = sdk("build", program="programs/lamp_shelf.gw.py")
    assert not built["warnings"], built["warnings"]
    answer = sdk_text("measure", bundle=built["bundle"])
    quoted = re.findall(r"^- `([^`]+)`", example, re.M) + re.findall(r"Y up, front `\+Z`\): `([^`]+)`", example)
    assert len(quoted) == 3, quoted
    for line in quoted:
        assert line in answer, (line, answer)


# M1-25's third review: each list was cut against a share of its own, never against what the rest of the report
# took, so on a large asset the build report passed 8 KB: the Mallotus's report is 5,244 characters on its own.
# `mallx` is the reference Mallotus with the review's additions: `cross` mesh() parts, each its own group with a
# 64-character name, closed boxes that cross themselves or two-sided folded leaf cards, and `points` attachment
# points with 57-character names on the trunk. The review measured 5,244; 8,288; 8,482; 10,718 and 12,395.
MALLX_ADDED = '''    for i in range(int(p.cross)):
        strip = [(-1, -0.2, 0), (1, -0.2, 0), (1, 0.2, 0), (-1, 0.2, 0)]
        wall = [(0.013, -0.5, -0.5), (0.013, 0.5, -0.5), (0.013, 0.5, 0.5), (0.013, -0.5, 0.5)]
        g = (f"x{i:02d}_" + "folded_leaf_card_with_a_long_descriptive_name_" * 2)[:64]
        if p.closed:
            c = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=float) * 0.1
            f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                          [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
            tree.part(mesh(np.concatenate([c, c + 0.05]), np.concatenate([f, f + 8])), group=g, material="leaf",
                      at=(3.1 * i + 0.123, 1.7 * i - 0.456, 0.789), turn=(7.3 * i, 11.1 * i, 23.7 * i))
            continue
        tree.part(mesh(np.array(strip + wall) * 0.137, [[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]], two_sided=True),
                  group=g, material="leaf", at=(3.1 * i + 0.123, 1.7 * i - 0.456, 0.789),
                  turn=(7.3 * i, 11.1 * i, 23.7 * i))
    for i in range(int(p.points)):
        tree.attach((f"p{i:02d}_" + "bird_perch_point_with_a_long_descriptive_name_" * 2)[:57], on=trunk,
                    at=(0.0123 * i, -0.0456, 0.3789 * i))
'''


def mallx() -> str:
    """The review's program, made from the reference Mallotus so the two cannot drift apart."""
    text = (Path(__file__).parent / "programs" / "mallotus.gw.py").read_text(encoding="utf-8")
    for old, new in (
        ("from greenware import Asset, ribbon, stem, streams",
         "import numpy as np\nfrom greenware import Asset, mesh, ribbon, stem, streams"),
        ('PARAMS = {"seed": 1901, "height": 7.0, "branches": 9}',
         'PARAMS = {"seed": 1901, "height": 7.0, "branches": 9, "cross": 6, "points": 20, "closed": 0}'),
        ('tree = Asset("mallotus")', 'tree = Asset("mallx")'),
        ("    tree.levels(", MALLX_ADDED + "    tree.levels("),
    ):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    return text


MALLX_CASES = {
    "the Mallotus alone": {"cross": 0, "points": 0},
    "six closed parts that cross themselves": {"cross": 6, "points": 0, "closed": 1},
    "six closed crossing parts and twenty points": {"cross": 6, "points": 20, "closed": 1},
    "six two-sided crossing leaf cards and twenty points": {"cross": 6, "points": 20, "closed": 0},
    "forty of each": {"cross": 40, "points": 40, "closed": 0},
}


@pytest.mark.parametrize("case", list(MALLX_CASES))
def test_the_build_report_of_a_large_asset_stays_inside_its_limit(workspace, case):
    """The whole build report and the measure's summary stay inside 32,000 characters on the SDK, the command line
    and MCP. The lists are cut against the room the rest of the report leaves, crossing rows first, and every list
    says how many it left out: with what is shown, that is every row the full measure lists. A far level does not
    repeat the open parts level 0 gives, and nothing is cut silently."""
    import greenware
    from greenware.measure.report import BUILD_OWN_CHARS

    params = MALLX_CASES[case]
    (workspace / "programs" / "mallx.gw.py").write_text(mallx(), encoding="utf-8")
    report = mcp_text("build", program="programs/mallx.gw.py", params=params)
    built = json.loads(report)
    answers = {
        "build, MCP": report,
        "build, command line": cli_text("build", program="programs/mallx.gw.py", params=params),
        "build, SDK": greenware.build(program="programs/mallx.gw.py", params=params).model_dump_json(),
        "measure, MCP": mcp_text("measure", bundle=built["bundle"]),
        "measure, command line": cli_text("measure", bundle=built["bundle"]),
        "measure, SDK": greenware.measure(bundle=built["bundle"]).model_dump_json(),
    }
    sizes = {way: len(text) for way, text in answers.items()}
    assert max(sizes.values()) <= REPORT_BUDGET, sizes
    res = json.loads(answers["measure, MCP"])
    assert res == built["measures"] == json.loads(answers["measure, SDK"]) == json.loads(answers["measure, command line"])
    # The build's own fields take no more than the room left for them.
    own = len(report) - len(json.dumps(built["measures"], separators=(",", ":"), ensure_ascii=False)) - len(
        json.dumps(built["warnings"], separators=(",", ":"), ensure_ascii=False))
    assert own <= BUILD_OWN_CHARS, own

    full = greenware.measure(bundle=built["bundle"], detail="full").model_dump(mode="json")
    crossing = res.get("self_crossing", [])
    assert len(crossing) + res.get("self_crossing_not_shown", 0) + res.get("not_checked_not_shown", 0) == \
        len(full.get("self_crossing", [])) == params["cross"]
    assert crossing == full.get("self_crossing", [])[:len(crossing)]
    if params["cross"]:  # always one row, and its warning
        assert crossing and crossing[0]["checked"]
        warned = [w for w in built["warnings"] if "cross" in w]
        assert len(warned) == len(crossing) + (1 if res.get("self_crossing_not_shown") else 0), warned
    for name in ("attachments", "groups"):
        assert len(res.get(name, [])) + res.get(f"{name}_not_shown", 0) == len(full.get(name, [])), name
    assert len(full.get("attachments", [])) == params["points"]
    first = None
    for level, whole in zip(res["levels"], full["levels"]):
        opened = [int(i) for i, c in whole["closure"].items() if not c["closed"]]
        closure = level["closure"]
        said = (sum(entry["count"] for entry in closure["open"].values())
                + closure.get("open_as_level_0", {}).get("parts", 0) + closure.get("open_not_shown", {}).get("parts", 0))
        assert said == len(opened) == closure["parts"] - closure["closed"], (level["level"], closure)
        if first is None:
            first = closure
            assert "open_as_level_0" not in closure
        for group, entry in closure["open"].items():
            if level["level"] and group in first["open"]:
                assert entry != first["open"][group], (level["level"], group)  # said once, at level 0


# M1-25's fourth review: the room kept for the build's own fields was a fixed 1,800 characters, assumed. A
# 64-character asset name with four far levels gave an 8,735-character build report, and with six 9,093; forty
# materials with 64-character names took the build's own fields to 3,541. Targets, flush faces and the parts
# record's warnings were never cut. Now the build's own fields are charged as they will be, its own lists are cut
# by size, and so is every list of the summary, each with a count.
LONG_NAME = "mallx_" + "q" * 58  # 64 characters, the longest an asset may have


def mallx_named(name: str, count: int) -> str:
    """The review's `mallx`, named `name`, with `count` levels."""
    text = mallx()
    for old, new in (('tree = Asset("mallx")', f'tree = Asset("{name}")'),
                     ('    tree.levels(culm="keep"', f'    tree.levels(count={count}, culm="keep"')):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    return text


BIG = '''import numpy as np

from greenware import Asset, box, mesh, ribbon, stem

PARAMS = {"materials": 1, "cross": 0, "points": 0, "flush": 0, "unknown": 0, "closed": 0}


def long(prefix, i, n=64):
    return (f"{prefix}{i:03d}_" + "a_long_descriptive_name_to_fill_the_report_" * 3)[:n]


def build(p):
    a = Asset("big")
    mats = [long("m", k) for k in range(int(p.materials))]
    for m in mats:
        a.material(m, base_color=(0.4, 0.5, 0.3))
    trunk = a.part(stem(3.0, (0.05, 0.01), sides=8), group="trunk", material=mats[0])
    for k, m in enumerate(mats[1:]):  # one box for each other material, so each is drawn
        a.part(box(0.1, 0.1, 0.1), group=long("b", k), material=m, at=(0.3 * k + 0.1234567, -0.7654321, 0))
    c = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=float) * 0.1
    f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                  [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    for i in range(int(p.cross)):  # two closed cubes in one mesh(), passing through each other
        a.part(mesh(np.concatenate([c, c + 0.05]), np.concatenate([f, f + 8])), group=long("x", i),
               material=mats[i % len(mats)], at=(3.1 * i + 0.123, 1.7 * i - 0.456, 0.789),
               turn=(7.3 * i, 11.1 * i, 23.7 * i))
    for i in range(int(p.points)):
        a.attach(long("p", i, 57), on=trunk, at=(0.0123 * i, -0.0456, 0.0789 * i))
    for i in range(int(p.flush)):  # two boxes whose top, bottom and side faces lie in one plane
        for j in range(2):
            a.part(box(0.1, 0.1, 0.1), group=long("f" if j else "e", i), material=mats[0],
                   at=(0.5 * i + 0.03 * j, 5.0, 0))
    for i in range(int(p.unknown)):  # a material neither declared nor a role: one warning each
        a.part(box(0.1, 0.1, 0.1), group=long("u", i), material=long("u", i), at=(0.3 * i, -9.0, 0))
    names = []
    for i in range(int(p.closed)):  # a ribbon is open, so its closed target is not met; a box's is
        a.part(ribbon(0.3, 0.08), group=long("r", i), material=mats[0], on=trunk, along=0.5, turn=(60, 0, 7.3 * i))
        a.part(box(0.1, 0.1, 0.1), group=long("k", i), material=mats[0], at=(0.3 * i, 9.0, 0))
        names += [long("r", i), long("k", i)]
    if names:
        a.targets(closed=names, warn=["closed"])
    return a
'''

# Each case could pass 8 KB before this fix, and `cut` names what must be cut for it to fit now.
SIZE_CASES = {
    "l4: a 64-character name, four levels": (LONG_NAME, {"cross": 40, "points": 40, "closed": 0}, 4, "own"),
    "l6: a 64-character name, six levels": (LONG_NAME, {"cross": 40, "points": 40, "closed": 0}, 6, "own"),
    "mats: 200 materials with 64-character names": ("big", {"materials": 200}, None, "materials"),
    "forty such materials and a full summary": ("big", {"materials": 40, "cross": 40, "points": 40}, None,
                                                "materials"),
    "very many targets": ("big", {"closed": 60}, None, "targets"),
    "very many flush faces": ("big", {"flush": 240}, None, "flush"),
    "very many warnings": ("big", {"unknown": 240}, None, "warnings"),
}


def every_row_is_shown_or_counted(built: dict, res: dict, full: dict) -> None:
    """Each list of the build report and of its summary: the rows shown plus the count left out are every row of
    the full measure (or of the bundle, for the build's own lists), and the rows shown are the full measure's."""
    folder = Path(built["bundle"])
    side = json.loads((folder / f"{built['asset']}.gw.json").read_text(encoding="utf-8"))
    inventory = json.loads((folder / side["files"]).read_text(encoding="utf-8"))
    pictures = {Path(p).name for p in built["pictures"]}
    files = [n for n in sorted({*inventory["files"], side["files"]}) if n not in pictures]
    for name, whole in (("materials", side["materials"]), ("files", files)):
        assert len(built[name]) + built.get(f"{name}_not_shown", 0) == len(whole), name
        assert set(built[name]) <= set(whole), name
    shown = [w for w in built["warnings"] if w in full.get("warnings", [])]
    assert len(shown) + built.get("warnings_not_shown", 0) == len(full.get("warnings", [])), built["warnings"]
    crossing = res.get("self_crossing", [])
    assert len(crossing) + res.get("self_crossing_not_shown", 0) + res.get("not_checked_not_shown", 0) == \
        len(full.get("self_crossing", []))
    assert crossing == full.get("self_crossing", [])[:len(crossing)]
    for name in ("attachments", "groups"):
        assert len(res.get(name, [])) + res.get(f"{name}_not_shown", 0) == len(full.get(name, [])), name
    targets, every = res["targets"], full["targets"]
    assert len(targets) + res.get("targets_not_shown", 0) == len(every)
    assert all(row in every for row in targets)
    unmet = sum(1 for row in every if not row["passed"]) - sum(1 for row in targets if not row["passed"])
    assert res.get("targets_not_met_not_shown", 0) == unmet
    first = None
    for level, whole in zip(res["levels"], full["levels"]):
        faces = level.get("flush_faces", [])
        assert len(faces) + level.get("flush_faces_not_shown", 0) == len(whole.get("flush_faces", [])), level["level"]
        assert faces == whole.get("flush_faces", [])[:len(faces)]
        opened = [int(i) for i, c in whole["closure"].items() if not c["closed"]]
        closure = level["closure"]
        said = (sum(entry["count"] for entry in closure["open"].values())
                + closure.get("open_as_level_0", {}).get("parts", 0) + closure.get("open_not_shown", {}).get("parts", 0))
        assert said == len(opened) == closure["parts"] - closure["closed"], (level["level"], closure)
        first = first or closure


def was_cut(built: dict, what: str) -> bool:
    res = built["measures"]
    return {
        "own": True,
        "materials": built.get("materials_not_shown", 0) > 0,
        "targets": res.get("targets_not_shown", 0) > 0 and res.get("targets_not_met_not_shown", 0) > 0,
        "flush": any(level.get("flush_faces_not_shown") for level in res["levels"]),
        "warnings": built.get("warnings_not_shown", 0) > 0,
    }[what]


@pytest.mark.parametrize("case", list(SIZE_CASES))
def test_no_build_report_passes_its_limit(workspace, case):
    """Each case that used to pass 8 KB, or could: the whole build report, as MCP text and as the SDK's JSON, and
    the measure's summary stay inside 32,000 characters; the build's `measures` is the measure's summary; every list
    says how many it left out, so with what is shown that is every row; and detail="full" still gives every row,
    with no limit, and says its size."""
    import greenware

    name, params, count, cut = SIZE_CASES[case]
    if name == "big":
        (workspace / "programs" / "big.gw.py").write_text(BIG, encoding="utf-8")
    else:
        (workspace / "programs" / f"{name}.gw.py").write_text(mallx_named(name, count), encoding="utf-8")
    program = f"programs/{name}.gw.py"
    report = mcp_text("build", program=program, params=params)
    built = json.loads(report)
    answers = {
        "build, MCP": report,
        "build, SDK": greenware.build(program=program, params=params).model_dump_json(),
        "measure, MCP": mcp_text("measure", bundle=built["bundle"]),
        "measure, SDK": greenware.measure(bundle=built["bundle"]).model_dump_json(),
    }
    sizes = {way: len(text) for way, text in answers.items()}
    assert max(sizes.values()) <= REPORT_BUDGET, sizes
    assert "size" not in built, built.get("size")
    if count:
        assert len(built["levels"]) == count
    res = json.loads(answers["measure, MCP"])
    assert res == built["measures"] == json.loads(answers["measure, SDK"])
    full = greenware.measure(bundle=built["bundle"], detail="full")
    assert len(full.model_dump_json()) == full.size["characters"]
    full = full.model_dump(mode="json")
    every_row_is_shown_or_counted(built, res, full)
    assert was_cut(built, cut), (cut, built.get("materials_not_shown"), built.get("warnings_not_shown"))
    if cut == "warnings":
        assert len(full["warnings"]) == 240
        assert any("more warnings from the parts record" in w for w in built["warnings"])
    if cut == "targets":
        assert len(full["targets"]) == 120 and any("more targets are not met" in w for w in built["warnings"])


def test_a_report_that_cannot_fit_is_given_whole_and_says_its_size(workspace, monkeypatch):
    """The floor. No real asset reaches it cheaply, so the limit is set to 1,500 characters, less than the build's
    own fields take: every list is cut to its least, the build still answers, on the SDK and MCP, and says its
    size and its limit. The measure's summary is still the build's `measures`, and no row goes uncounted."""
    import greenware
    from greenware.measure import report as sizes

    monkeypatch.setattr(sizes, "REPORT_CHARS", 1500)
    (workspace / "programs" / "big.gw.py").write_text(BIG, encoding="utf-8")
    params = {"materials": 6, "cross": 3, "points": 4, "unknown": 3, "closed": 2}
    for text in (mcp_text("build", program="programs/big.gw.py", params=params),
                 greenware.build(program="programs/big.gw.py", params=params).model_dump_json()):
        built = json.loads(text)
        assert built["size"] == {"characters": len(text), "limit": 1500}, built.get("size")
        assert built["files"] == [] and built["materials"] == [], (built["files"], built["materials"])
        res = built["measures"]
        assert len(res["self_crossing"]) == 1 and not res.get("attachments") and not res.get("groups")
        assert len([w for w in built["warnings"] if w.startswith("material ")]) == 1
        assert sum(1 for row in res["targets"] if not row["passed"]) == 1
        assert res == json.loads(mcp_text("measure", bundle=built["bundle"]))
        full = greenware.measure(bundle=built["bundle"], detail="full").model_dump(mode="json")
        every_row_is_shown_or_counted(built, res, full)
    assert "1,500" in greenware.build(program="programs/big.gw.py", params=params).text()


PANELS = '''from greenware import Asset, ribbon

PARAMS = {"hard": False}


def build(p):
    a = Asset("panels")
    a.material("green", base_color=(0.2, 0.5, 0.1))
    for i in range(1700):
        a.part(ribbon(0.3, 0.08), group="leaf", material="green", at=(i % 50, i // 50, 0))
    a.targets(closed=["leaf"], warn=[] if p.hard else ["closed"])
    return a
'''


def test_large_closure_target_keeps_a_warning_and_counts_the_open_parts(workspace):
    import greenware
    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport

    program = "programs/panels.gw.py"
    Path(program).write_text(PANELS, encoding="utf-8")
    build_args = {"program": program}
    hard_args = {"program": program, "params": {"hard": True}}

    def cli_text(op, *, error=False, **kw):
        proc = subprocess.run(cli_args(op, **kw), capture_output=True, text=True, timeout=900)
        assert proc.returncode == (2 if error else 0), (proc.stdout, proc.stderr)
        return proc.stdout.strip()

    async def ask(transport, bundle):
        async with Client(transport) as client:
            async def call(op, kw, error=False):
                res = await client.call_tool(op, kw, raise_on_error=False)
                (answer,) = [c.text for c in res.content if c.type == "text"]
                assert res.is_error == error, answer[:2000]
                return answer

            return (
                await call("build", build_args),
                await call("measure", {"bundle": bundle}),
                await call("measure", {"bundle": bundle, "detail": "full"}),
                await call("build", hard_args, error=True),
            )

    built_text = greenware.build(**build_args).model_dump_json()
    built = json.loads(built_text)
    bundle = built["bundle"]
    transport = StdioTransport(command=sys.executable, args=["-m", "greenware", "mcp", "--workspace", str(workspace)],
                               env=dict(os.environ))
    mcp_build, mcp_summary, mcp_full, mcp_hard = asyncio.run(ask(transport, bundle))
    build_replies = (built_text, cli_text("build", **build_args), mcp_build)
    summary_replies = (greenware.measure(bundle=bundle).model_dump_json(), cli_text("measure", bundle=bundle),
                       mcp_summary)
    full_replies = (greenware.measure(bundle=bundle, detail="full").model_dump_json(),
                    cli_text("measure", bundle=bundle, detail="full"), mcp_full)
    sizes = {op: list(map(len, replies)) for op, replies in
             (("build", build_replies), ("summary", summary_replies), ("full", full_replies))}
    print(sizes)
    assert max(sizes["build"] + sizes["summary"]) <= REPORT_BUDGET, sizes
    # Everything but the build's times, which differ from run to run.
    untimed = [{k: v for k, v in answer.items() if k != "timing_s"}
               for answer in (built, json.loads(build_replies[1]), json.loads(mcp_build))]
    assert untimed[0] == untimed[1] == untimed[2]
    summary = built["measures"]
    assert all(json.loads(reply) == summary for reply in summary_replies)
    (target,) = summary["targets"]
    assert target["name"] == "closed" and not target["passed"] and target["warning"]
    sample = target["open_parts"]
    assert 0 < len(sample) < 1700
    assert target["open_parts_not_shown"] == 1700 - len(sample)
    assert target["message"] in built["warnings"]
    assert str(sample) in target["message"] and f"{1700 - len(sample):,} more" in target["message"]
    full_pointer = ' (see measure(bundle, detail="full") for every ID)'
    assert target["message"].endswith(full_pointer)

    full = json.loads(full_replies[0])
    assert all(json.loads(reply) == full for reply in full_replies)
    (full_target,) = full["targets"]
    all_ids = [int(part) for part, item in full["levels"][0]["closure"].items() if not item["closed"]]
    assert len(all_ids) == 1700 and full_target["open_parts"] == all_ids
    assert sample == all_ids[:len(sample)] and "open_parts_not_shown" not in full_target

    hard = sdk("build", **hard_args)
    assert hard == json.loads(cli_text("build", error=True, **hard_args)) == json.loads(mcp_hard)
    assert hard["error"]["code"] == "TARGET_FAILED"
    assert hard["error"]["message"] == target["message"].removesuffix(full_pointer)


FAROP = '''from greenware import Asset, box, ribbon, stem

PARAMS = {}


def build(p):
    a = Asset("farop")
    trunk = a.part(stem(2.0, (0.05, 0.01), sides=8), group="trunk", material="bark")
    for k in range(3):
        a.part(ribbon(0.3, 0.08), group="keepleaf", material="leaf", on=trunk, along=0.3 + 0.2 * k,
               turn=(60, 0, 100.0 * k))
    for k in range(4):
        a.part(ribbon(0.3, 0.08), group="thinleaf", material="leaf", on=trunk, along=0.2 + 0.2 * k,
               turn=(50, 0, 40.0 + 90.0 * k))
    for k in range(2):
        a.part(box(0.1, 0.1, 0.1), group="solid", material="bark", at=(0.5 + 0.3 * k, 0, 0.05))
    a.levels(count=3, thinleaf="thin")
    return a
'''


def test_a_far_level_counts_the_open_parts_it_shares_with_level_0(workspace):
    """A small asset with room to spare. `keepleaf`'s three ribbons are open at every level; `thinleaf` is
    thinned, so its open parts differ at each far level. Level 0 lists both. Each far level lists only `thinleaf`,
    and counts `keepleaf` in `open_as_level_0`, on the SDK, the command line and MCP."""
    (workspace / "programs" / "farop.gw.py").write_text(FAROP, encoding="utf-8")
    bundle = sdk("build", program="programs/farop.gw.py")["bundle"]
    res = three_ways("measure", bundle=bundle)
    levels = [level["closure"] for level in res["levels"]]
    assert len(levels) == 3
    assert levels[0]["open"]["keepleaf"] == {"count": 3, "parts": [1, 2, 3]}, levels[0]
    assert "thinleaf" in levels[0]["open"] and "open_as_level_0" not in levels[0]
    for closure in levels[1:]:
        assert closure["open_as_level_0"] == {"groups": 1, "parts": 3}, closure
        assert "keepleaf" not in closure["open"] and "thinleaf" in closure["open"], closure
        assert "open_not_shown" not in closure
    assert "3 open parts in 1 group as at level 0" in sdk_text("measure", bundle=bundle)
