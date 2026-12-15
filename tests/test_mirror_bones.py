"""M1-52: one side of a figure, its bones and its meshes, mirrored to make the other, influences and all.

`geom.mirror_bones` gives the counterpart of each bone ending in _L or _R, across the asset's X plane, through its
`at` and `toward`, with its role's side swapped; centre bones stay themselves. `geom.mirror_mesh` with `bones`,
`joints` and `weights` moves each vertex's influences to the paired bones with their own weights. The pair program
below is a hip and spine, a left leg and arm authored as lopsided meshes in their bones' frames, and the right side
made from them: so a mirrored frame, a mesh mirrored the wrong way or an influence on the wrong side shows."""
from __future__ import annotations

import dataclasses
from pathlib import Path

import numpy as np
import pytest

from greenware import geom
from greenware.bundle.frame import TO_GLTF, from_gltf
from greenware.bundle.pose import posed
from greenware.bundle.read import read_bundle
from greenware.errors import Fault
from helpers.three_ways import every_route, sdk

PAIR = "programs/pair.gw.py"
PAIR_SOURCE = '''\
"""M1-52's mirrored pair: a centre hip and spine, a left leg and arm as lopsided meshes, and the right side mirrored."""
import numpy as np

from greenware import Asset, box, geom, mesh

PARAMS = {}

SKELETON = [
    {"name": "hips", "on": None, "at": (0, 0, 0.5), "role": "hips"},
    {"name": "spine", "on": "hips", "length": 0.30, "role": "spine"},
    {"name": "thigh_L", "on": "hips", "at": (0.06, 0, -0.03), "toward": (0.12, -0.08, -1), "length": 0.24,
     "role": "left_upper_leg"},
    {"name": "shin_L", "on": "thigh_L", "length": 0.22, "role": "left_lower_leg"},
    {"name": "upper_arm_L", "on": "spine", "at": (0.10, 0, 0.26), "toward": (1, -0.2, -0.4), "length": 0.18,
     "role": "left_upper_arm"},
    {"name": "lower_arm_L", "on": "upper_arm_L", "length": 0.16, "role": "left_lower_arm"},
]
LIMBS = {"thigh_L": 0.045, "shin_L": 0.035, "upper_arm_L": 0.032, "lower_arm_L": 0.026}


def limb(length, radius, sides=8, rings=7):
    """A tapering prism along the bone's own +Z, bulging towards its own +X, capped at both ends."""
    turn = np.arange(sides) * (2.0 * np.pi / sides)
    pts = []
    for i in range(rings):
        r = radius * (1.0 - 0.3 * i / (rings - 1))
        bulge = 1.0 + 0.6 * np.maximum(np.cos(turn), 0.0)
        pts += list(zip(r * bulge * np.cos(turn), r * np.sin(turn), np.full(sides, length * i / (rings - 1))))
    pts += [(0.0, 0.0, 0.0), (0.0, 0.0, length)]
    idx = []
    for i in range(rings - 1):
        for j in range(sides):
            a, b = i * sides + j, i * sides + (j + 1) % sides
            idx += [(a, b, b + sides), (a, b + sides, a + sides)]
    low, high, top = rings * sides, rings * sides + 1, (rings - 1) * sides
    for j in range(sides):
        idx += [(low, (j + 1) % sides, j), (high, top + j, top + (j + 1) % sides)]
    return np.asarray(pts), np.asarray(idx)


def build(p):
    a = Asset("pair")
    bone = {}
    for s in SKELETON + geom.mirror_bones(SKELETON):
        bone[s["name"]] = a.bone(s["name"], on=bone.get(s["on"]), at=s.get("at"), toward=s.get("toward"),
                                 length=s.get("length", 0.0), role=s.get("role"))
    a.part(box(0.20, 0.12, 0.10), group="pelvis", material="cloth", on=bone["hips"])
    a.part(box(0.16, 0.10, 0.30, at=(0, 0, 0.15)), group="torso", material="cloth", on=bone["spine"])
    for name, radius in LIMBS.items():
        length = next(s["length"] for s in SKELETON if s["name"] == name)
        pos, idx = limb(length, radius)
        a.part(mesh(pos, idx), group="limb", material="skin", on=bone[name])
        mp, mi = geom.mirror_mesh(pos, idx, axis="x")  # in the bone's own frame
        a.part(mesh(mp, mi), group="limb", material="skin", on=bone[name[:-2] + "_R"])
    return a
'''
LEFT = ["thigh_L", "shin_L", "upper_arm_L", "lower_arm_L"]
BONES = ["hips", "spine", *LEFT, "thigh_R", "shin_R", "upper_arm_R", "lower_arm_R"]
MIRROR = np.diag([-1.0, 1.0, 1.0])  # the asset's X plane, the same in glTF's frame


def _skeleton() -> list[dict]:
    namespace: dict = {}
    exec(compile(PAIR_SOURCE, "pair.gw.py", "exec"), namespace)
    return namespace["SKELETON"]


@pytest.fixture
def pair(workspace):
    Path(PAIR).write_text(PAIR_SOURCE, encoding="utf-8")
    r = sdk("build", program=PAIR)
    assert "error" not in r, r
    return r, read_bundle(workspace / r["bundle"])


def _all(b):
    """Every vertex of the skinned mesh: rest place in the program's frame, joints and weights, and its primitive."""
    prims = b.levels[0][1]
    rest = np.concatenate([from_gltf(np.asarray(p.positions, np.float64)) for p in prims])
    joints = np.concatenate([np.asarray(p.joints) for p in prims])
    weights = np.concatenate([np.asarray(p.weights) for p in prims])
    return prims, rest, joints, weights


def _partners(rest: np.ndarray) -> np.ndarray:
    """For each vertex, a vertex at its mirror place (within a micrometre); every vertex has one."""
    mirrored = rest @ MIRROR
    d = np.abs(mirrored[:, None, :] - rest[None, :, :]).max(axis=2)
    partner = d.argmin(axis=1)
    assert d[np.arange(len(rest)), partner].max() < 1e-6, "the pair is not symmetric"
    return partner


def _influences(names, joints, weights) -> list[dict]:
    return [{names[int(j)]: float(w) for j, w in zip(js, ws) if w > 0} for js, ws in zip(joints, weights)]


# The calls on arrays alone.

def _quad():
    pos = np.array([[0.1, 0.0, 0.0], [0.3, 0.0, 0.0], [0.3, 0.2, 0.1], [0.1, 0.2, 0.0]])
    idx = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)
    return pos, idx


def test_mirror_mesh_as_before_returns_what_it_returned():
    pos, idx = _quad()
    nrm = np.tile([0.0, 0.0, 1.0], (4, 1))
    uv = np.zeros((4, 2))
    col = np.ones((4, 3))
    assert len(geom.mirror_mesh(pos, idx)) == 2
    assert len(geom.mirror_mesh(pos, idx, normals=nrm, uv0=uv, colors=col)) == 5
    before = geom.mirror_mesh(pos, idx, normals=nrm, uv0=uv, colors=col)
    joints = np.array([[0, 1], [1, 0], [2, 0], [0, 0]])
    weights = np.array([[0.75, 0.25], [1.0, 0.0], [0.5, 0.5], [1.0, 0.0]])
    after = geom.mirror_mesh(pos, idx, normals=nrm, uv0=uv, colors=col, bones=["spine", "arm_L", "arm_R"],
                             joints=joints, weights=weights)
    assert len(after) == 7
    for a, b in zip(before, after):
        assert a.dtype == b.dtype and np.array_equal(a, b)
    np.testing.assert_array_equal(after[5], [[0, 2], [2, 0], [1, 0], [0, 0]])
    np.testing.assert_array_equal(after[6], weights)
    assert after[5].dtype == joints.dtype


def test_a_double_mirror_gives_back_the_mesh_and_its_influences():
    pos, idx = _quad()
    bones = ["hips", "hand_l", "hand_r", "thumb_L", "thumb_R"]
    joints = np.array([[1, 3, 0, 0], [3, 1, 0, 0], [0, 0, 0, 0], [2, 4, 1, 0]], dtype=np.uint8)
    weights = np.array([[0.6, 0.4, 0, 0], [0.8, 0.2, 0, 0], [1, 0, 0, 0], [0.5, 0.3, 0.2, 0]], dtype=np.float32)
    once = geom.mirror_mesh(pos, idx, bones=bones, joints=joints, weights=weights)
    twice = geom.mirror_mesh(once[0], once[1], bones=bones, joints=once[2], weights=once[3])
    np.testing.assert_array_equal(once[2], [[2, 4, 0, 0], [4, 2, 0, 0], [0, 0, 0, 0], [1, 3, 2, 0]])
    np.testing.assert_array_equal(twice[0], pos)
    np.testing.assert_array_equal(twice[1], idx)
    np.testing.assert_array_equal(twice[2], joints)
    np.testing.assert_array_equal(twice[3], weights)
    assert twice[3].dtype == np.float32 and np.allclose(twice[3].sum(axis=1), 1.0)


@pytest.mark.parametrize("bones, refused, words", [
    (["hips", "arm_L"], "arm_L", "no counterpart: arm_R"),
    (["hips", "arm_L", "arm_R", "arm_r"], "arm_L", "could pair"),
    (["hips", "arm_L", "arm_r"], "arm_L", "could pair with arm_r"),
    (["hips", "arm_L", "arm_R", "Hips"], "hips", "more than once"),
])
def test_an_absent_or_ambiguous_counterpart_is_refused(bones, refused, words):
    pos, idx = _quad()
    joints = np.array([[0, 1]] * 4)
    weights = np.array([[0.5, 0.5]] * 4)
    with pytest.raises(Fault) as e:
        geom.mirror_mesh(pos, idx, bones=bones, joints=joints, weights=weights)
    assert f"bone {refused} " in str(e.value) and words in str(e.value), str(e.value)
    assert e.value.next


def test_influences_need_their_bones():
    pos, idx = _quad()
    with pytest.raises(ValueError, match="bones, joints and weights together"):
        geom.mirror_mesh(pos, idx, joints=np.zeros((4, 1), int), weights=np.ones((4, 1)))
    with pytest.raises(ValueError, match="joints must be places in bones"):
        geom.mirror_mesh(pos, idx, bones=["hips"], joints=np.ones((4, 1), int), weights=np.ones((4, 1)))
    for axis in ("y", "z"):  # across Y or Z a bone keeps its side
        with pytest.raises(Fault, match="keeps its side"):
            geom.mirror_mesh(pos, idx, axis=axis, bones=["hips"], joints=np.zeros((4, 1), int), weights=np.ones((4, 1)))


def test_centre_bones_stay_themselves_and_roles_swap_sides():
    skeleton = _skeleton()
    right = geom.mirror_bones(skeleton)
    assert [b["name"] for b in right] == ["thigh_R", "shin_R", "upper_arm_R", "lower_arm_R"]
    assert [b["on"] for b in right] == ["hips", "thigh_R", "spine", "upper_arm_R"]
    assert [b["role"] for b in right] == ["right_upper_leg", "right_lower_leg", "right_upper_arm", "right_lower_arm"]
    assert right[0]["at"] == (-0.06, 0.0, -0.03) and right[0]["toward"] == (-0.12, -0.08, -1.0)
    assert right[1]["at"] is None and right[1]["toward"] is None  # straight on, as its original
    # A side already there is left as it is.
    assert geom.mirror_bones(skeleton + right) == []


def test_a_double_mirror_gives_back_the_bones():
    skeleton = _skeleton()
    centre, left = skeleton[:2], skeleton[2:]
    back = geom.mirror_bones(centre + geom.mirror_bones(skeleton))
    for want, got in zip(left, back):
        assert got == {"name": want["name"], "on": want["on"], "at": want.get("at") and tuple(map(float, want["at"])),
                       "toward": want.get("toward") and tuple(map(float, want["toward"])),
                       "length": want["length"], "role": want["role"]}
    assert len(back) == len(left)


@pytest.mark.parametrize("change, words", [
    (lambda s: s[2].update(role="right_upper_leg"), "could pair two ways"),
    (lambda s: s.append({"name": "shin_r", "on": "hips"}), "could pair with shin_r"),
    (lambda s: s[0].update(at=(0.01, 0, 0.5)), "centre bone hips is not on the mirror plane"),
    (lambda s: s[1].update(toward=(1, 0, 0.2)), "centre bone spine is not on the mirror plane"),
    (lambda s: s[2].update(role="jaw"), "has no other side"),
    (lambda s: s.append({"name": "arm_R", "on": "spine", "at": (-0.2, 0, 0.2)})
     or s.append({"name": "arm_L", "on": "spine", "at": (0.25, 0, 0.2)})
     or s.append({"name": "finger_L", "on": "arm_L"}), "arm_R is not the mirror of arm_L"),
])
def test_mirror_bones_refuses_what_it_cannot_mirror(change, words):
    skeleton = _skeleton()
    change(skeleton)
    with pytest.raises(Fault) as e:
        geom.mirror_bones(skeleton)
    assert words in str(e.value), str(e.value)
    assert e.value.next


def test_bones_mirror_across_x_only():
    with pytest.raises(Fault, match="keeps its side"):
        geom.mirror_bones(_skeleton(), axis="y")


# The pair, built.

def test_the_pair_builds_alike_three_ways(workspace):
    Path(PAIR).write_text(PAIR_SOURCE, encoding="utf-8")
    r = every_route("build", program=PAIR)
    assert r["asset"] == "pair" and r["parts"] == 10, r


def test_each_mirrored_bone_is_the_reflection_of_its_original_and_right_handed(pair):
    _, b = pair
    bones = {e["name"]: e for e in b.sidecar["skeleton"]["bones"]}
    assert list(bones) == BONES
    for name in LEFT:
        left, right = bones[name], bones[name[:-2] + "_R"]
        assert right["parent"] == counterpart(left["parent"]) and right["length"] == left["length"]
        assert np.allclose(right["head"], MIRROR @ left["head"], atol=1e-6), name
        lx, ly, lz = (np.asarray(a) for a in left["axes"])
        rx, ry, rz = (np.asarray(a) for a in right["axes"])
        # M F S: reflected, with the bone's own X turned back, so it is still a proper turn.
        assert np.allclose(rx, -(MIRROR @ lx), atol=1e-6) and np.allclose(ry, MIRROR @ ly, atol=1e-6), name
        assert np.allclose(rz, MIRROR @ lz, atol=1e-6), name
        assert np.linalg.det(np.stack([rx, ry, rz], axis=1)) == pytest.approx(1.0, abs=1e-6), name
    # In the GLB too: each bone's rest place in the asset.
    from greenware.bundle.skin import worlds

    rest = dict(zip(BONES, worlds(b.skin.bones)))
    s = np.diag([-1.0, 1.0, 1.0])  # the bone's own X, as its node holds it
    for name in LEFT:
        want = MIRROR @ rest[name][:3, :3] @ s
        assert np.allclose(rest[name[:-2] + "_R"][:3, :3], want, atol=2e-6), name
        assert np.allclose(rest[name[:-2] + "_R"][:3, 3], MIRROR @ rest[name][:3, 3], atol=2e-6), name


def counterpart(name: str) -> str:
    return name[:-2] + "_R" if name.endswith("_L") else name


def test_each_vertex_takes_its_mirrors_influences_paired(pair):
    """Greenware weighs the right side itself; what it gives each right vertex is mirror_mesh's remap of what it
    gave the left vertex there, bone for bone and weight for weight, and the centre parts are symmetric too."""
    _, b = pair
    names = [bone.name for bone in b.skin.bones]
    assert names == BONES
    _, rest, joints, weights = _all(b)
    partner = _partners(rest)
    _, moved_joints, moved_weights = geom.mirror_mesh(rest, np.zeros((1, 3), np.uint32), bones=names,
                                                      joints=joints, weights=weights)[1:]
    want = _influences(names, moved_joints, moved_weights)
    got = _influences(names, joints[partner], weights[partner])
    assert got == want
    assert np.allclose(weights.sum(axis=1), 1.0, atol=1e-6) and np.allclose(moved_weights.sum(axis=1), 1.0, atol=1e-6)
    # Both sides are bent by their own bones: the left arm's vertices never lean on a right bone.
    left_only = {i for i, n in enumerate(names) if n.endswith("_L")}
    right_only = {i for i, n in enumerate(names) if n.endswith("_R")}
    for p_inf, x in zip(_influences(names, joints, weights), rest[:, 0]):
        sides = {n[-2:] for n in p_inf if n[-2:] in ("_L", "_R")}
        assert sides <= ({"_L"} if x > 1e-9 else {"_R"} if x < -1e-9 else {"_L", "_R"}), (p_inf, x)
    assert left_only and right_only


def _turned(skin, turns: dict[str, np.ndarray]):
    """The skin held in one pose: each named bone turned in its own frame from rest, the rest at rest."""
    from greenware.bundle.skin import qmul

    rot = np.asarray(skin.rotations[:, :1], np.float64).copy()
    for i, bone in enumerate(skin.bones):
        if bone.name in turns:
            rot[i, 0] = qmul(rot[i, 0], turns[bone.name])
    return dataclasses.replace(skin, times=np.zeros(1, np.float32), rotations=rot)


def _mirrored_turn(q) -> np.ndarray:
    """A turn in a left bone's own frame as its mirror bone takes it: S R S with S its own X turned back (the
    bone's node frame keeps X), so the axis (x, y, z) becomes (x, -y, -z) by the same angle."""
    x, y, z, w = q
    return np.array([x, -y, -z, w])


def test_an_asymmetric_pose_moves_one_side_and_its_mirror_the_other(pair):
    """Bend only the left elbow, about a slanted axis in its own frame: only left vertices move. The mirrored turn
    on the right elbow moves the right side to the mirror of where the left went, vertex for vertex."""
    from greenware.bundle.skin import about

    _, b = pair
    prims, rest, _, _ = _all(b)
    partner = _partners(rest)
    turn = about(TO_GLTF @ np.array([1.0, 0.3, 0.2]), 50.0)
    left_pose = np.concatenate([from_gltf(posed(p, _turned(b.skin, {"lower_arm_L": turn}), 0.0)) for p in prims])
    right_pose = np.concatenate([from_gltf(posed(p, _turned(b.skin, {"lower_arm_R": _mirrored_turn(turn)}), 0.0))
                                 for p in prims])
    moved = np.abs(left_pose - rest).max(axis=1) > 1e-6
    assert moved.sum() > 20 and (rest[moved, 0] > 0.05).all(), "only the left arm moves"
    assert np.abs(left_pose - rest).max() > 0.05
    assert np.abs(right_pose[partner] - left_pose @ MIRROR).max() < 2e-6
    assert (np.abs(right_pose - rest).max(axis=1) > 1e-6).sum() == moved.sum()
    # The test clip bends each bone about its own X, which mirrors to itself: the right elbow's sample is the mirror
    # of the left's, as each engine plays it.
    n, i_l, i_r = len(BONES), BONES.index("lower_arm_L"), BONES.index("lower_arm_R")
    for k in (1, 3):
        at_l = np.concatenate([from_gltf(posed(p, b.skin, 4.0 * i_l + k)) for p in prims])
        at_r = np.concatenate([from_gltf(posed(p, b.skin, 4.0 * i_r + k)) for p in prims])
        assert np.abs(at_r[partner] - at_l @ MIRROR).max() < 2e-6, k
    assert len(b.sidecar["skeleton"]["clip"]["samples_s"]) == 2 * n + 1


# The review's follow-ups (12 December 2026).

@pytest.mark.parametrize("extra, words, renamed", [
    ({"name": "thumb", "on": "lower_arm_L"}, "bone thumb hangs from lower_arm_L, a sided bone", "thumb_L"),
    ({"name": "arm_L_twist", "on": "upper_arm_L"}, "bone arm_L_twist hangs from upper_arm_L", "arm_twist_L"),
    ({"name": "L_arm", "on": "spine", "at": (0.1, 0, 0.2)}, "centre bone L_arm is not on the mirror plane", "arm_L"),
    ({"name": "LeftArm", "on": "spine", "at": (0.1, 0, 0.2)}, "centre bone LeftArm is not on the mirror plane",
     "Arm_L"),
    ({"name": "arm", "on": "spine", "role": "left_shoulder"}, "bone arm has the role left_shoulder", "arm_L"),
])
def test_a_bone_that_is_sided_without_an_ending_is_refused(extra, words, renamed):
    """Left out without a word, such a bone kept its right-side vertices on the left bone."""
    with pytest.raises(Fault) as e:
        geom.mirror_bones(_skeleton() + [extra])
    assert words in str(e.value), str(e.value)
    assert f"as {renamed} " in e.value.next, e.value.next


def test_a_centre_bone_on_the_plane_is_still_kept():
    assert [b["name"] for b in geom.mirror_bones(_skeleton() + [{"name": "neck", "on": "spine", "length": 0.1}])] == [
        "thigh_R", "shin_R", "upper_arm_R", "lower_arm_R"]


@pytest.mark.parametrize("names", [["hips", "arm_L_twist", "arm_R_twist"], ["hips", "L_arm", "R_arm"],
                                   ["hips", "LeftArm", "RightArm"]])
def test_mirror_mesh_refuses_a_side_not_at_the_end_of_a_name(names):
    pos, idx = _quad()
    with pytest.raises(Fault) as e:
        geom.mirror_mesh(pos, idx, bones=names, joints=np.array([[0, 1]] * 4), weights=np.array([[0.5, 0.5]] * 4))
    assert f"bone {names[1]} names a side but not at the end" in str(e.value), str(e.value)
    assert "with its side at the end" in e.value.next


def test_mirror_mesh_pairs_only_the_bones_a_vertex_leans_on():
    """foot_L has no counterpart, but no vertex leans on it: an empty slot naming it is left as it is."""
    pos, idx = _quad()
    bones = ["hips", "foot_L", "arm_L", "arm_R"]
    joints = np.array([[2, 0], [2, 1], [3, 0], [0, 1]])
    weights = np.array([[0.75, 0.25], [1.0, 0.0], [1.0, 0.0], [1.0, 0.0]])
    _, _, j, w = geom.mirror_mesh(pos, idx, bones=bones, joints=joints, weights=weights)
    np.testing.assert_array_equal(j, [[3, 0], [3, 1], [2, 0], [0, 1]])
    np.testing.assert_array_equal(w, weights)
    with pytest.raises(Fault, match="bone foot_L has no counterpart"):
        geom.mirror_mesh(pos, idx, bones=bones, joints=joints, weights=np.full((4, 2), 0.5))


@pytest.mark.parametrize("own_axis", ["x", "y", "z"])
def test_a_turn_about_each_own_axis_mirrors_by_the_written_rule(pair, own_axis):
    """The rule the catalogue and the skill give: a turn about the bone's own axis (x, y, z) becomes (x, -y, -z) on
    its mirror, the same angle. So a bend about its own X is the same turn on both sides, and a turn about its own Y
    or Z changes sign; the same turn reused on the right is wrong there by centimetres."""
    from greenware.bundle.skin import about

    _, b = pair
    prims, rest, _, _ = _all(b)
    partner = _partners(rest)
    axis = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}[own_axis]
    mirrored_axis = (axis[0], -axis[1], -axis[2])

    def pose(turns):  # each turn is (bone, axis in the bone's own frame, degrees)
        skin = _turned(b.skin, {bone: about(TO_GLTF @ np.asarray(a), deg) for bone, a, deg in turns})
        return np.concatenate([from_gltf(posed(p, skin, 0.0)) for p in prims])

    for bone in ("upper_arm_L", "thigh_L"):
        left = pose([(bone, axis, 40.0)])
        right = pose([(counterpart(bone), mirrored_axis, 40.0)])
        assert np.abs(left - rest).max() > 0.01, (bone, own_axis)
        assert np.abs(right[partner] - left @ MIRROR).max() < 2e-6, (bone, own_axis)
        reused = pose([(counterpart(bone), axis, 40.0)])
        off = np.abs(reused[partner] - left @ MIRROR).max()
        assert (off < 2e-6) if own_axis == "x" else (off > 0.01), (bone, own_axis, off)
