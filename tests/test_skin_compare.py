"""M0-20: the skin compare finds each way an engine can bend a skinned asset wrongly.

A receipt made from the bundle's own reference pose, in each engine's frame and with its vertices shuffled, passes;
each spoil (a mirror, a bone bent the wrong way, a missing pose, a rigid skin, a dropped hand, a swapped axis in
the combined pose, a wrong parent, a head out of place) fails with words that name it."""
from __future__ import annotations

import copy
import dataclasses

import numpy as np
import pytest

from greenware.author.bones import COMBINED_AXIS, COMBINED_DEG
from greenware.bundle.frame import TO_GLTF, from_gltf
from greenware.bundle.pose import posed
from greenware.bundle.read import read_bundle
from greenware.bundle.skin import about, qmul
from greenware.matrix.compare import compare
from greenware.matrix.engines import FRAMES
from greenware.matrix.skin import compare_skin, reference
from helpers.three_ways import sdk

ENGINES = ["blender", "godot", "three", "unity", "unreal"]


@pytest.fixture
def figure(workspace):
    return read_bundle(workspace / sdk("build", program="programs/figure.gw.py")["bundle"])


def _to(engine: str, points) -> list:
    f = FRAMES[engine]
    return (f.scale * (np.asarray(points, np.float64) @ f.axes.T)).tolist()


def _receipt(bundle, engine: str = "three", poses: dict | None = None, rest=None, seed: int = 7) -> dict:
    """A receipt that bends exactly as the bundle says, vertices shuffled as an engine might."""
    ref = reference(bundle)
    rest = ref["rest"] if rest is None else rest
    poses = ref["poses"] if poses is None else poses
    order = np.random.default_rng(seed).permutation(len(rest))
    return {"skin": {
        "skinned_by": "engine",
        "bones": [{"name": n, "parent": ref["parents"][n], "head": _to(engine, [h])[0]} for n, h in ref["heads"].items()],
        "rest": {"position": _to(engine, rest[order])},
        "poses": [{"at": t, "position": _to(engine, poses[t][order]),
                   "bones": {n: _to(engine, [h])[0] for n, h in ref["posed_heads"][t].items()}} for t in ref["samples"]],
    }}


def _poses_of(bundle, skin=None, weights=None) -> dict:
    """The program-frame poses of a changed skin or changed weights, every sample."""
    skin = skin or bundle.skin
    out = {}
    for t in bundle.sidecar["skeleton"]["clip"]["samples_s"]:
        parts = []
        for i, p in enumerate(bundle.levels[0][1]):
            q = dataclasses.replace(p, weights=weights[i]) if weights is not None else p
            parts.append(from_gltf(posed(q, skin, t)))
        out[float(t)] = np.concatenate(parts)
    return out


@pytest.mark.parametrize("engine", ENGINES)
def test_a_receipt_that_bends_as_the_bundle_says_passes_in_every_frame(figure, engine):
    bad, checks = compare_skin(engine, _receipt(figure, engine), figure)
    assert bad == [], bad
    assert checks["places_covered"] == checks["places"] and checks["skinned_by"] == "engine"
    assert max(checks["pose_worst_mm"].values()) < 1e-3 and checks["bone_pose_worst_mm"] < 1e-3


def test_a_mirrored_engine_fails_at_rest(figure):
    r = _receipt(figure)
    r["skin"]["rest"]["position"] = [[-x, y, z] for x, y, z in r["skin"]["rest"]["position"]]
    bad, _ = compare_skin("three", r, figure)
    assert any("where the bundle has none" in m for m in bad), bad


def test_a_knee_bent_the_wrong_way_fails_at_its_samples(figure):
    """The shin is bone 4: its top is at 17 s and its bottom at 19 s; swapping them is a knee bent backwards."""
    ref = reference(figure)
    poses = dict(ref["poses"])
    poses[17.0], poses[19.0] = ref["poses"][19.0], ref["poses"][17.0]
    bad, checks = compare_skin("three", _receipt(figure, poses=poses), figure)
    assert any(m.startswith("skin at 17 s") for m in bad) and any(m.startswith("skin at 19 s") for m in bad), bad
    assert not any(m.startswith("skin at 5 s") for m in bad), bad


def test_a_missing_pose_fails(figure):
    r = _receipt(figure)
    r["skin"]["poses"] = [p for p in r["skin"]["poses"] if p["at"] != 37.0]
    bad, _ = compare_skin("three", r, figure)
    assert "skin at 37 s: no pose from the engine" in bad, bad


def test_a_rigid_skin_fails_where_the_joints_blend(figure):
    """Each vertex wholly on its strongest bone: right at rest, wrong at every bent joint."""
    rigid = []
    for p in figure.levels[0][1]:
        w = np.zeros_like(p.weights)
        w[np.arange(len(w)), np.argmax(p.weights, axis=1)] = 1.0
        rigid.append(w)
    bad, _ = compare_skin("three", _receipt(figure, poses=_poses_of(figure, weights=rigid)), figure)
    assert any("more than 0.5 mm" in m for m in bad), bad


def test_a_dropped_hand_fails(figure):
    ref = reference(figure)
    where = figure.sidecar["values"]["part"]
    part = np.concatenate([np.rint(p.uv_sets[where["set"]][:, "xy".index(where["channel"])])
                           for p in figure.levels[0][1]]).astype(int)
    keep = part != 8  # the hand
    bad, _ = compare_skin("three", _receipt(figure, rest=ref["rest"][keep],
                                            poses={t: v[keep] for t, v in ref["poses"].items()}), figure)
    assert any("reach" in m and "places" in m for m in bad), bad


def test_a_swapped_axis_in_the_combined_pose_fails(figure):
    """An engine that read the quaternion's y and z the other way round turns each bone about (1, -0.5, 0.25) in
    glTF; only the combined pose, at 37 s, turns about a slanted axis, so only it shows."""
    skin = copy.deepcopy(figure.skin)
    k = 4 * len(skin.bones) + 1
    axis = TO_GLTF @ np.asarray(COMBINED_AXIS)
    swapped = np.array([axis[0], axis[2], axis[1]])
    for i in range(len(skin.bones)):
        skin.rotations[i, k] = qmul(skin.rotations[i, 0].astype(np.float64), about(swapped, COMBINED_DEG))
    bad, _ = compare_skin("three", _receipt(figure, poses=_poses_of(figure, skin=skin)), figure)
    assert [m for m in bad if m.startswith("skin at")] and all(m.startswith("skin at 37 s") for m in bad
                                                               if m.startswith("skin at")), bad


def test_a_wrong_parent_and_a_misplaced_head_fail(figure):
    r = _receipt(figure)
    bones = {b["name"]: b for b in r["skin"]["bones"]}
    bones["hand_l"]["parent"] = "upper_arm_l"
    bones["foot_l"]["head"] = [c + 0.001 for c in bones["foot_l"]["head"]]
    bad, _ = compare_skin("three", r, figure)
    assert "bone hand_l: parent 'upper_arm_l', expected 'lower_arm_l'" in bad, bad
    assert any(m.startswith("bone foot_l: head at rest off by") for m in bad), bad


@pytest.mark.parametrize("off_mm, passes", [(0.4, True), (0.6, False)])
def test_the_pose_tolerance_is_half_a_millimetre(figure, off_mm, passes):
    ref = reference(figure)
    poses = {t: v + np.array([off_mm / 1000, 0, 0]) if t == 5.0 else v for t, v in ref["poses"].items()}
    bad, _ = compare_skin("three", _receipt(figure, poses=poses), figure)
    assert (bad == []) == passes, bad


def test_the_receipt_says_who_skinned(figure):
    r = _receipt(figure, "unreal")
    r["skin"]["skinned_by"] = "receipt"
    bad, checks = compare_skin("unreal", r, figure)
    assert bad == [] and checks["skinned_by"] == "receipt", bad
    del r["skin"]["skinned_by"]
    bad, _ = compare_skin("unreal", r, figure)
    assert any(m.startswith("skin: skinned_by None") for m in bad), bad


def test_a_receipt_without_a_skin_fails_and_a_boneless_asset_wants_none(workspace, figure):
    assert compare_skin("three", {}, figure)[0] == ["skin: missing from the receipt"]
    box = read_bundle(workspace / sdk("build", program="programs/box.gw.py")["bundle"])
    assert compare_skin("three", _receipt(figure), box)[0] == ["skin: the engine reports a skin, the bundle has none"]
    assert compare_skin("three", {}, box) == ([], {})


def test_the_matrix_compare_includes_the_skin(figure):
    bad, checks = compare("three", {"asset": "figure"}, figure)
    assert "skin: missing from the receipt" in bad and "skin" not in checks
