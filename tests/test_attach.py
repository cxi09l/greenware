"""M0-18: attachment points arrive native in every engine.

`attach(name, on=, at=)` writes an empty node socket_<name> in the GLB, in the node its part rides in, and an
entry in the sidecar with its part and role; each engine makes it native, and its receipt gives every
socket's place (within 0.1 mm of the bundle) and axes, at rest and with each joint at each limit.

The test program is tests/programs/bracket.gw.py, built with its arm on a hinge and without one."""
from __future__ import annotations

import json
import math
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from pydantic import ValidationError

from conftest import validate_glbs
from greenware import Asset, box
from greenware.bundle.frame import TO_GLTF
from greenware.bundle.read import node_rest, read_bundle
from greenware.matrix.corners import bundle_corners, socket_frames
from greenware.matrix.engines import FRAMES
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways

BRACKET = "programs/bracket.gw.py"
LONGEST = "s" + "0123456789" * 5 + "abcdef"
SOCKETS = {"socket_wall": ("bracket", 0), "socket_tip": ("arm", 1), "socket_lamp": ("arm", 2),
           f"socket_{LONGEST}": ("bracket", 0)}
PINNED = {
    "box": "4ab9a1713cdb150ea20f972d92e4779d6165845695564de3c4eaced6de23de59",
    "bush": "0eafd0dac7463dbba848d1110107aa5885dec9915b177f5e91640e203f9d4798",
    "cabinet": "dda5dd4eb61e30367ee0e1c5db6f0633db24355834fbd5c2c0195b2d8c389527",
    "frame": "469ff841a04a62429faf8f5f001827a75725b3b5aa4e86c23755fc52a7f25989",
    "made": "50b8b4b67619fe70fd2c8b84f07cb0cb4ffeb0aee47668d6a3b6b9c5289d9ec2",
    "plant": "27a696181ee4a5111e7c32a03cf8a6f4b89538d3138989f149a6d2243aa6be1a",
    "port": "da2484fc1428506ed57b7cb6620600a7fa79d37f1cf6c13413b12b1511587746",
    "tagged": "4428bb422a1f3bdd8a4d0b46b1f027e9b72c76bac445c3d68f1f2ff22a892159",
}


@pytest.fixture
def bracket(workspace):
    return workspace


def rot(axis: str, deg: float) -> np.ndarray:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    if axis == "x":
        return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def test_attach_refuses_what_it_cannot_place():
    a = Asset("kit")
    base = a.part(box(1, 1, 1), group="base", material="wood")
    for name in ("1st", "has space", "", LONGEST + "x"):
        with pytest.raises(ValueError, match="attachment point"):
            a.attach(name, on=base)
    a.attach(LONGEST, on=base, at=(0, 0, 1))
    with pytest.raises(ValueError, match="already named"):
        a.attach(LONGEST, on=base)
    other = Asset("other").part(box(1, 1, 1), group="lid", material="wood")
    for on in (other, None, "base"):
        with pytest.raises(ValueError, match="on= must be a part"):
            a.attach("grip", on=on)
    with pytest.raises(ValueError, match="finite"):
        a.attach("grip", on=base, at=(0, float("nan"), 0))
    with pytest.raises(ValueError, match="3 numbers"):
        a.attach("grip", on=base, at=(0, 0))
    rec = a.to_record(source="", params={})
    assert rec["attachments"] == [{"name": LONGEST, "on": 0, "at": [0.0, 0.0, 1.0]}]
    assert "attachments" not in Asset("plain").to_record(source="", params={})  # absent, not empty


def test_the_record_refuses_what_attach_refuses():
    a = Asset("kit")
    a.part(box(1, 1, 1), group="base", material="wood")
    rec = a.to_record(source="", params={})
    PartsRecord.model_validate({**rec, "attachments": [{"name": "grip", "on": 0}]})
    for bad, why in (([{"name": "grip", "on": 1}], "does not have"),
                     ([{"name": "grip", "on": 0}, {"name": "grip", "on": 0, "at": [0, 0, 1]}], "two attachment"),
                     ([{"name": LONGEST + "x", "on": 0}], "at most 57"),
                     ([{"name": "grip", "on": 0, "at": [0, float("inf"), 0]}], "finite"),
                     ([{"name": "grip", "on": 0, "role": "hand"}], "Extra inputs"),
                     ([{"name": "grip", "on": -1}], "greater than or equal")):
        with pytest.raises(ValidationError, match=why):
            PartsRecord.model_validate({**rec, "attachments": bad})


@pytest.mark.parametrize("swing", [1, 0])
def test_attachment_points_are_empty_nodes_in_the_node_their_part_rides_in(bracket, swing):
    built = three_ways("build", program=BRACKET, params={"swing": swing})
    b = read_bundle(bracket / built["bundle"])
    doc = b.levels[0][0]
    names = [n["name"] for n in doc["nodes"]]
    parent = {c: names[i] for i, n in enumerate(doc["nodes"]) for c in n.get("children", [])}
    want = {k: ((v, p) if swing else ("bracket", p)) for k, (v, p) in SOCKETS.items()}
    expect_nodes = ["bracket", "arm", *SOCKETS] if swing else ["bracket", *SOCKETS]
    assert names == expect_nodes
    for i, n in enumerate(doc["nodes"]):
        if n["name"].startswith("socket_"):
            assert "mesh" not in n and "children" not in n and parent[i] == want[n["name"]][0]
    side = b.sidecar["attachments"]
    assert [(a["node"], a["parent"], a["part"]) for a in side] == [(k, *v) for k, v in want.items()]
    assert all(a["role"] == a["name"] and a["node"] == "socket_" + a["name"] for a in side)
    assert ("joints" in b.sidecar) == bool(swing)
    record = json.loads((bracket / built["bundle"] / "bracket.parts.json").read_text(encoding="utf-8"))
    assert [a["name"] for a in record["attachments"]] == [k[len("socket_"):] for k in SOCKETS]


def test_each_attachment_point_is_where_its_part_and_at_say(bracket):
    """Worked by hand: the plate turned 30 degrees about Z; the arm on it at (0.05, -0.02, 0.3) turned -20; the
    holder on the arm at (0.24, 0, -0.015) tilted 15 about X; the lamp point on the holder at (0.012, -0.007,
    -0.031). Each frame's axes are its part's."""
    for swing in (1, 0):
        b = read_bundle(bracket / sdk("build", program=BRACKET, params={"swing": swing})["bundle"])
        frames = socket_frames(b)
        side = {a["node"]: a for a in b.sidecar["attachments"]}
        plate, arm, holder = rot("z", 30), rot("z", 30) @ rot("z", -20), rot("z", 10) @ rot("x", 15)
        arm_at = plate @ np.array([0.05, -0.02, 0.3])
        holder_at = arm_at + arm @ np.array([0.24, 0.0, -0.015])
        want = {
            "socket_wall": (plate @ np.array([0.0, 0.01, 0.2]), plate),
            "socket_tip": (arm_at + arm @ np.array([0.25, 0.004, 0.006]), arm),
            "socket_lamp": (holder_at + holder @ np.array([0.012, -0.007, -0.031]), holder),
            f"socket_{LONGEST}": (plate @ np.array([-0.1, -0.01, 0.35]), plate),
        }
        for name, (place, axes) in want.items():
            assert np.abs(frames[name][:3, 3] - place).max() < 1e-6, name
            assert np.abs(frames[name][:3, :3] - axes).max() < 1e-6, name
            assert np.abs(np.asarray(side[name]["position"]) - place).max() <= 5e-7, name


def test_attachment_points_move_with_their_part(bracket):
    """The arm swung to 80 degrees about its Z: the tip and the lamp turn with it about the arm's pivot; the
    plate's points stay."""
    b = read_bundle(bracket / sdk("build", program=BRACKET)["bundle"])
    rest = socket_frames(b)
    pivot = np.asarray(b.sidecar["joints"][0]["pivot"])
    turn = rot("z", 30) @ rot("z", -20) @ rot("z", 80) @ (rot("z", 30) @ rot("z", -20)).T  # about the arm's Z
    swung = socket_frames(b, "arm", 80)
    for name in ("socket_tip", "socket_lamp"):
        assert np.abs(swung[name][:3, 3] - (pivot + turn @ (rest[name][:3, 3] - pivot))).max() < 1e-6
        assert np.abs(swung[name][:3, :3] - turn @ rest[name][:3, :3]).max() < 1e-6
    for name in ("socket_wall", f"socket_{LONGEST}"):
        assert np.array_equal(swung[name], rest[name])


def test_socket_names_cannot_collide_with_other_nodes(workspace):
    head = "from greenware import Asset, box, hinge\n\n\ndef build(p):\n"
    cases = {
        "clash": "    a = Asset('clash')\n    b = a.part(box(1, 1, 1), group='base', material='wood')\n"
                 "    a.part(box(1, 1, 1), group='socket_a', material='wood', on=b, moves=hinge('z', (0, 90)))\n"
                 "    a.attach('a', on=b)\n    return a\n",
        "socket_x": "    a = Asset('socket_x')\n    b = a.part(box(1, 1, 1), group='base', material='wood')\n"
                    "    a.attach('x', on=b)\n    return a\n",
    }
    for name, body in cases.items():
        (workspace / "programs" / f"{name}.gw.py").write_text(head + body, encoding="utf-8")
        r = three_ways("build", program=f"programs/{name}.gw.py")
        assert r["error"]["code"] == "BAD_RECORD" and "which another node has" in r["error"]["message"], r


@pytest.mark.parametrize("program", sorted(PINNED))
def test_assets_without_attachment_points_are_unchanged(workspace, program):
    built = sdk("build", program=f"programs/{program}.gw.py")
    b = read_bundle(workspace / built["bundle"])
    assert built["fingerprint"] == PINNED[program]
    assert b.sidecar["attachments"] == []
    record = json.loads((workspace / built["bundle"] / f"{program}.parts.json").read_text(encoding="utf-8"))
    assert "attachments" not in record
    assert not any(n["name"].startswith("socket_") for n in b.levels[0][0]["nodes"])


BRACKET_PINNED = {1: "9494212156fad0f2025d8cc2f7dcf35650c08d031871bb2f616bf902a9e231a8",
                  0: "35a44d260eb18363338bb29b7a2eab6238adc4d0455218bdb28e0c3c0ed0a2d1"}


@pytest.mark.parametrize("swing", [1, 0])
def test_the_brackets_fingerprints_are_the_same_on_every_python(bracket, swing):
    assert sdk("build", program=BRACKET, params={"swing": swing})["fingerprint"] == BRACKET_PINNED[swing]


@pytest.mark.parametrize("swing", [1, 0])
def test_the_bracket_checks_and_validates(bracket, swing):
    """With attachment points the node tree is in the fingerprint, with or without moving parts, and check
    agrees with the build; the Khronos validator finds no errors."""
    built = sdk("build", program=BRACKET, params={"swing": swing})
    r = three_ways("check", bundle=built["bundle"])
    assert r["ok"] and r["moved"] == [] and r["recorded"] == r["files"] == r["rebuilt"] == built["fingerprint"]
    (report,) = validate_glbs([bracket / built["bundle"] / "bracket.glb"])
    assert report["errors"] == 0, report


# The compare: a receipt made from the bundle's own frames, in each engine's frame, then spoiled.

def _engine_frames(engine: str, frames: dict, parents: dict) -> list[dict]:
    f = FRAMES[engine]
    out = []
    for name, m in frames.items():
        turned = f.axes @ m[:3, :3] @ f.axes.T
        out.append({"name": name, "parent": parents[name], "position": (f.scale * (f.axes @ m[:3, 3])).tolist(),
                    "axes": turned.T.tolist()})
    return out


def _receipt(engine: str, built: dict, b) -> dict:
    f = FRAMES[engine]
    rest = bundle_corners(b)
    parents = {a["node"]: a["parent"] for a in b.sidecar["attachments"]}
    joints = []
    for j in b.sidecar.get("joints", []):
        from greenware.matrix.corners import moved_corners

        def corners(at):
            c = moved_corners(b, j["node"], at)
            return {"position": (f.scale * c.position @ f.axes.T).tolist(), "normal": (c.normal @ f.axes.T).tolist()}

        joints.append({"node": j["node"], "parent": j["parent"], "kind": j["kind"], "limits": list(j["limits"]),
                       "pivot": (f.scale * (f.axes @ np.asarray(j["pivot"]))).tolist(),
                       "moved": [{"at": at, "corners": corners(at),
                                  "sockets": _engine_frames(engine, socket_frames(b, j["node"], at), parents)}
                                 for at in j["limits"]]})
    lo, hi = (f.scale * (f.axes @ np.asarray(built["bounds"][k])) for k in ("min", "max"))
    return {"asset": built["asset"], "bounds": {"min": np.minimum(lo, hi).tolist(), "max": np.maximum(lo, hi).tolist()},
            "picture": "picture.png",
            "levels": [{"level": 0, "triangles": built["levels"][0]["triangles"], "materials": built["materials"]}],
            "corners": {"position": (f.scale * rest.position @ f.axes.T).tolist(),
                        "normal": (rest.normal @ f.axes.T).tolist(),
                        "uv": {str(k): a.tolist() for k, a in rest.uv.items()}, "material": rest.material.tolist()},
            "two_sided": [], "joints": joints, "sockets": _engine_frames(engine, socket_frames(b), parents)}


def _matrix(built: dict, receipt: dict, engine: str):
    from greenware import matrix

    def readback(engine, bundle_dir, out):
        from helpers.stand_in import comparison, loaded

        out.mkdir(parents=True, exist_ok=True)
        return {**receipt, "loaded": loaded(bundle_dir), **comparison(engine, bundle_dir, out)}, 0.0

    with patch("greenware.matrix.run.run_engine", readback):
        (e,) = matrix(built["bundle"], [engine]).engines
    return e


@pytest.mark.parametrize("engine", ["blender", "three", "godot", "unity", "unreal"])
def test_the_compare_maps_each_engines_frame_back(bracket, engine):
    """A receipt that holds the bundle's own frames in an engine's frame (Unity's and Unreal's are mirrored,
    Unreal's in centimetres) passes the socket and joint checks, at rest and at each limit. (Its corners do not
    wind as each engine winds its fronts, so only those checks are asked of it.)"""
    built = sdk("build", program=BRACKET)
    b = read_bundle(bracket / built["bundle"])
    e = _matrix(built, _receipt(engine, built, b), engine)
    assert not [m for m in e.mismatches if m.startswith(("socket", "joint"))], e.mismatches
    assert e.checks["sockets"]["sockets"] == 4 and e.checks["sockets"]["position_worst_mm"] < 1e-6
    assert e.checks["sockets"]["axes_worst"] < 1e-9
    assert all(m["sockets_worst_mm"] < 1e-6 for m in e.checks["joints"]["moved"].values())


SPOILS = {
    "exact": None,
    "a socket missing": "socket: socket_wall missing",
    "an extra socket": "socket: ['socket_grip'] are not in the bundle",
    "a socket 0.2 mm off": "socket: socket_lamp off by 0.20 mm",
    "a socket turned 1 degree": "socket: socket_lamp turned off",
    "the wrong parent": "socket socket_lamp: rides in 'bracket'",
    "no sockets in the receipt": "socket: None is not a list",
    "a socket left behind by its joint": "joint arm at 80: socket: socket_lamp off by",
    "no sockets at a limit": "joint arm at -80: socket: None is not a list",
    "sockets where the bundle has none": "sockets: the engine reports 1, the bundle has none",
}


@pytest.mark.parametrize("spoil", sorted(SPOILS))
def test_the_matrix_finds_a_socket_that_slipped(bracket, spoil):
    built = sdk("build", program=BRACKET if spoil != "sockets where the bundle has none" else "programs/box.gw.py")
    b = read_bundle(bracket / built["bundle"])
    if spoil == "sockets where the bundle has none":
        receipt = _receipt("blender", built, b)
        receipt["sockets"] = [{"name": "socket_x", "parent": "box", "position": [0, 0, 0], "axes": np.eye(3).tolist()}]
    else:
        receipt = _receipt("blender", built, b)
        sockets = {s["name"]: s for s in receipt["sockets"]}
        lamp = sockets["socket_lamp"]
        if spoil == "a socket missing":
            receipt["sockets"] = [s for s in receipt["sockets"] if s["name"] != "socket_wall"]
        elif spoil == "an extra socket":
            receipt["sockets"].append({**lamp, "name": "socket_grip"})
        elif spoil == "a socket 0.2 mm off":
            lamp["position"][2] += 0.0002
        elif spoil == "a socket turned 1 degree":
            lamp["axes"] = (np.asarray(lamp["axes"]) @ rot("x", 1).T).tolist()
        elif spoil == "the wrong parent":
            lamp["parent"] = "bracket"
        elif spoil == "no sockets in the receipt":
            del receipt["sockets"]
        elif spoil == "a socket left behind by its joint":  # hung on the root: it stays at rest when the arm swings
            moved = receipt["joints"][0]["moved"][1]
            rest = {s["name"]: s for s in receipt["sockets"]}
            moved["sockets"] = [rest[s["name"]] if s["name"] == "socket_lamp" else s for s in moved["sockets"]]
        elif spoil == "no sockets at a limit":
            del receipt["joints"][0]["moved"][0]["sockets"]
    e = _matrix(built, receipt, "blender")
    expect = SPOILS[spoil]
    if expect is None:
        assert e.ok, e.mismatches
    else:
        assert not e.ok and any(m.startswith(expect) for m in e.mismatches), e.mismatches


# What each engine makes of an attachment point, as its receipt names the type.
NATIVE = {"unreal": "StaticMeshSocket", "unity": "Transform", "godot": "Marker3D", "blender": "EMPTY",
          "three": "Object3D"}


@pytest.mark.engine
def test_attachment_points_land_alike_in_all_five(bracket):
    """The bracket through every engine, with its swinging arm and without: each engine's own
    attachment points (Unreal sockets, Unity transforms, Godot markers, Blender empties, three.js objects) in
    the node their part rides in, within 0.1 mm and 1e-5 of the bundle's frames, at rest and with the arm at
    each limit."""
    from engines.common import keep

    kept = {}
    for swing in (1, 0):
        built = sdk("build", program=BRACKET, params={"swing": swing})
        result = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
        assert sorted(e["engine"] for e in result["engines"]) == ["blender", "godot", "three", "unity", "unreal"]
        for e in result["engines"]:
            assert e["ok"], (swing, e["engine"], e["mismatches"], e["error"])
            assert e["checks"]["unmatched"] == 0 and e["checks"]["facing"] == 1.0, e
            s = e["checks"]["sockets"]
            assert s["sockets"] == 4 and s["position_worst_mm"] < 0.01 and s["axes_worst"] < 1e-5, (e["engine"], s)
            assert s["types"] == [NATIVE[e["engine"]]], (e["engine"], s)
            if swing:
                moved = e["checks"]["joints"]["moved"]
                assert len(moved) == 2 and all(m["sockets_worst_mm"] < 0.01 for m in moved.values()), e
        tag = "swing" if swing else "fixed"
        kept |= {f"bracket-{tag}.matrix.json": result, f"bracket-{tag}.matrix.png": Path(result["sheet"]),
                 f"bracket-{tag}.build.json": built}
    keep("M0-18", kept)
