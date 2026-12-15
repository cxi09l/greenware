"""Read the placed attachment frames from the five native importers (M1-34)."""
import json
from math import cos, radians, sin
from pathlib import Path

import numpy as np
import pytest

from engines.common import keep
from greenware.matrix.engines import FRAMES
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine

PROGRAM = """from greenware import Asset, box, hinge


PARAMS = {"rigged": 0}


def build(p):
    a = Asset("swivel_rig" if p.rigged else "swivel")
    base_shape = box(0.25, 0.18, 0.08)
    arm_shape = box(0.27, 0.04, 0.05, at=(0.135, 0, 0))
    if p.rigged:
        root = a.bone("root_bone", at=(0.1, -0.2, 0.3), toward=(0, -1, 0), length=0.1)
        tip = a.bone("arm_bone", on=root, at=(0.04, -0.08, 0.065), toward=(1, 0, 1), length=0.27)
        a.part(base_shape, group="base", material="wood", on=root)
        arm = a.part(arm_shape, group="arm", material="metal", on=tip)
    else:
        base = a.part(base_shape, group="base", material="wood", at=(0.1, -0.2, 0.3), turn=(12, -24, 37))
        arm = a.part(arm_shape, group="arm", material="metal", on=base, at=(0.04, -0.08, 0.065),
                     turn=(-21, 35, 16), moves=hinge("z", (-37, 58)))
    a.attach("neutral", on=arm, at=(0.08, 0, 0.025))
    a.attach("euler", on=arm, at=(0.17, 0, 0.025), turn=(25, -36, 42))
    a.attach("aim", on=arm, at=(0.26, 0, 0.025), facing=(2, -3, 1), up=(-1, 2, 4))
    return a
"""

NATIVE = {"unreal": "StaticMeshSocket", "unity": "Transform", "godot": "Marker3D",
          "blender": "EMPTY", "three": "Object3D"}


def xyz_turn(turn):
    # Rotate each basis vector about the fixed X, Y, and Z axes in that order.
    axes = np.eye(3)
    for i, degrees in enumerate(turn):
        c, s = cos(radians(degrees)), sin(radians(degrees))
        axis = np.eye(3)[i]
        axes = c * axes + s * np.cross(axis, axes) + (1 - c) * axes[:, i, None] * axis
    return axes.T


def attachment_basis(name):
    if name == "euler":
        return xyz_turn((25, -36, 42))
    if name == "aim":
        front = np.array([2, -3, 1]) / np.sqrt(14)
        right = np.cross((-1, 2, 4), front)
        right /= np.linalg.norm(right)
        return np.column_stack((right, -front, np.cross(front, right)))
    return np.eye(3)


def frame_fields(position, axes):
    return {"position_m": position.tolist(), "right": axes[:, 0].tolist(),
            "front": (-axes[:, 1]).tolist(), "up": axes[:, 2].tolist()}


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in NATIVE])
@pytest.mark.parametrize("rigged", [pytest.param(False, id="hinge"), pytest.param(True, id="bone")])
def test_native_attachment_frames_match_measure(workspace, engine, rigged):
    source = workspace / ("swivel_rig.gw.py" if rigged else "swivel.gw.py")
    source.write_text(PROGRAM, encoding="utf-8")
    built = sdk("build", program=source.name, params={"rigged": int(rigged)})
    assert "error" not in built, built
    measured = sdk("measure", bundle=built["bundle"], detail="full")
    assert "error" not in measured, measured
    frames = {row["name"]: row for row in measured["attachments"]}

    result = sdk("matrix", bundle=built["bundle"], engines=[engine])
    (report,) = result["engines"]
    assert report["ok"], (report["error"], report["mismatches"])
    kind = "SkeletalMeshSocket" if rigged and engine == "unreal" else NATIVE[engine]
    assert report["checks"]["sockets"]["types"] == [kind]

    # The receipt axes and position come from the placed transform in each engine's own frame.
    receipt = json.loads(Path(report["receipt"]).read_text(encoding="utf-8"))
    sockets = {row["name"]: row for row in receipt["sockets"]}
    distances = {"neutral": 0.08, "euler": 0.17, "aim": 0.26}
    assert set(frames) == set(distances)
    assert len(receipt["sockets"]) == len(distances)
    if rigged:
        # +Z points along each bone, with +X projected perpendicular to it.
        base = xyz_turn((90, 0, 0))
        arm = base @ xyz_turn((0, 45, 0))
        parent = "arm_bone"
        assert report["checks"]["skin"]["attachment_pose_worst_mm"] <= 0.5
        poses = receipt["skin"]["poses"]
        assert len(poses) == 5  # two ends of each bone's range and the combined pose
    else:
        base = xyz_turn((12, -24, 37))
        arm = base @ xyz_turn((-21, 35, 16))
        parent = "arm"
        poses = receipt["joints"][0]["moved"]
        assert len(poses) == 2
    origin = np.array([0.1, -0.2, 0.3]) + base @ [0.04, -0.08, 0.065]
    mapping = FRAMES[engine]
    to_program = mapping.axes.T
    comparisons = {}
    for name, distance in distances.items():
        native = sockets[f"socket_{name}"]
        assert native["parent"] == parent
        position = mapping.to_program(native["position"])
        axes = to_program @ np.asarray(native["axes"]).T @ mapping.axes
        readback = frame_fields(position, axes)
        expected = frame_fields(origin + arm @ [distance, 0, 0.025], arm @ attachment_basis(name))
        for key, value in expected.items():
            np.testing.assert_allclose(readback[key], value, atol=1e-5, rtol=0, err_msg=f"{name} {key} in {engine}")
            # measure reports four decimal places.
            np.testing.assert_allclose(readback[key], frames[name][key], atol=6e-5, rtol=0,
                                       err_msg=f"{name} {key} from measure in {engine}")
        comparisons[name] = {"native": native, "in_program_frame": readback,
                             "measure": frames[name], "expected_in_program_frame": expected}

    picture = Path(report["picture"])
    assert picture.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    name = built["asset"]
    keep("M1-34", {
        f"{name}.{engine}.png": picture,
        f"{name}.{engine}.frames.json": {
            "engine": engine, "bundle_generation": measured["bundle_generation"],
            "fingerprint": measured["fingerprint"], "attachments": comparisons,
            "pose_unit": "seconds" if rigged else "degrees",
            "poses": [{"at": pose["at"], "sockets": pose["sockets"]} for pose in poses],
            "checks": report["checks"]["sockets"],
        },
    })
