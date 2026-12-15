"""M0-20: bones, skin weights and the test clip, written as a glTF skin, alike through the SDK, the CLI and MCP.

`bone(name, on=, at=, toward=, length=, role=)` makes named frames: a bone's head is its origin and its own +Z runs
along it; `at` and `toward` are in the parent bone's frame, `at` defaulting to the parent's tail and `toward` to
straight on; its X is the parent's X squared to its Z. Parts on bones are skinned to them, blended across each joint,
at most four bones a vertex, as whole 255ths. Every skinned asset carries the test clip `test`, LINEAR, which bends
each bone through its role's range in turn, then turns every bone at once about a slanted axis.

The figure (tests/programs/figure.gw.py) is a hip, spine and head with a left leg and a left arm only, the limbs
leaving at slants, so a mirrored or swapped axis in an engine shows."""
from __future__ import annotations

import json

import numpy as np
import pytest

from conftest import validate_glbs
from greenware.author.bones import COMBINED_AXIS, COMBINED_DEG, NO_ROLE_RANGE, clip_range
from greenware.bundle.frame import TO_GLTF, from_gltf
from greenware.bundle.pose import posed
from greenware.bundle.read import doc_nodes, read_bundle
from greenware.bundle.skin import about, matrix, qmul, worlds
from helpers.three_ways import sdk, three_ways

FIGURE = "programs/figure.gw.py"
BONES = ["hips", "spine", "head", "thigh_l", "shin_l", "foot_l", "upper_arm_l", "lower_arm_l", "hand_l"]


def _built(workspace, program: str = FIGURE, params: dict | None = None):
    r = sdk("build", program=program, params=params or {})
    assert "error" not in r, r
    return r, read_bundle(workspace / r["bundle"])


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float64)
    return v / np.linalg.norm(v)


def _frame(parent: dict | None, at=None, toward=(0.0, 0.0, 1.0)) -> dict:
    """A bone's head and axes in the asset, by the rule written out again here: `at` and `toward` in the parent's
    frame, `at` the parent's tail by default; X the parent's X squared to Z; Y = Z x X."""
    if parent is None:
        return {"head": np.asarray(at, dtype=np.float64), "axes": np.eye(3), "length": 0.0}
    r = parent["axes"]  # columns X, Y, Z
    head = parent["head"] + (r @ np.asarray(at, dtype=np.float64) if at is not None
                             else parent["length"] * r[:, 2])
    z = r @ _unit(toward)
    xp = r[:, 0]
    x = _unit(xp - (xp @ z) * z)
    return {"head": head, "axes": np.stack([x, np.cross(z, x), z], axis=1)}


def _figure_by_hand(s: float = 1.0) -> dict[str, dict]:
    f: dict[str, dict] = {}

    def put(name, parent, length, **kw):
        f[name] = {**_frame(f.get(parent), **kw), "length": length * s}

    put("hips", None, 0.0, at=(0, 0, 0.5 * s))
    put("spine", "hips", 0.30)
    put("head", "spine", 0.12)
    put("thigh_l", "hips", 0.24, at=(0.06 * s, 0, -0.03 * s), toward=(0.12, -0.08, -1))
    put("shin_l", "thigh_l", 0.22)
    put("foot_l", "shin_l", 0.08, toward=(0, 1, 0.35))
    put("upper_arm_l", "spine", 0.18, at=(0.10 * s, 0, 0.26 * s), toward=(1, -0.2, -0.4))
    put("lower_arm_l", "upper_arm_l", 0.16)
    put("hand_l", "lower_arm_l", 0.06)
    return f


def test_the_figure_builds_alike_three_ways(workspace):
    r = three_ways("build", program=FIGURE)
    assert r["asset"] == "figure" and r["parts"] == 9 and r["materials"] == ["cloth", "skin"], r
    assert [lv["file"] for lv in r["levels"]] == ["figure.glb"], r
    side = json.loads((workspace / r["bundle"] / "figure.gw.json").read_text(encoding="utf-8"))
    sk = side["skeleton"]
    assert [b["name"] for b in sk["bones"]] == BONES
    assert [b["parent"] for b in sk["bones"]] == ["figure", "hips", "spine", "hips", "thigh_l", "shin_l", "spine",
                                                 "upper_arm_l", "lower_arm_l"]
    assert sk["influences"] == 4 and sk["weights"] == {"rule": "joint-planes-1", "blend": 0.25}
    assert [p["bone"] for p in side["parts"]] == BONES


def test_each_bone_is_the_frame_its_program_gives(workspace):
    """Heads and axes in the asset at rest, in the program's frame, worked out by hand, to the micrometre."""
    _, b = _built(workspace)
    hand = _figure_by_hand()
    for entry in b.sidecar["skeleton"]["bones"]:
        want = hand[entry["name"]]
        assert np.allclose(entry["head"], want["head"], atol=1e-6), entry["name"]
        assert np.allclose(np.asarray(entry["axes"]).T, want["axes"], atol=1e-6), entry["name"]
        assert entry["length"] == pytest.approx(want["length"]), entry["name"]
    # The left leg leaves to the left (+X) and down.
    thigh = hand["thigh_l"]["axes"][:, 2]
    assert thigh[0] > 0 and thigh[2] < -0.9


def test_a_bone_runs_along_its_nodes_own_y_in_the_glb(workspace):
    """Each bone's node, composed from the root, is its frame turned into glTF's: the bone's +Z becomes the node's
    own +Y, and its head is the node's origin."""
    _, b = _built(workspace)
    rest = worlds(b.skin.bones)
    for entry, w in zip(b.sidecar["skeleton"]["bones"], rest):
        axes = np.asarray(entry["axes"]).T
        assert np.allclose(w[:3, :3], TO_GLTF @ axes @ TO_GLTF.T, atol=2e-6), entry["name"]
        assert np.allclose(from_gltf(w[:3, 3][None])[0], entry["head"], atol=2e-6), entry["name"]


def test_the_glb_holds_the_skin_and_the_test_clip(workspace):
    r, b = _built(workspace)
    doc, prims = b.levels[0]
    root = doc["nodes"][0]
    assert root == {"name": "figure", "mesh": 0, "skin": 0, "children": [1]}
    assert [n["name"] for n in doc["nodes"][1:]] == BONES
    (skin,) = doc["skins"]
    assert skin["joints"] == list(range(1, 10)) and skin["skeleton"] == 1
    ibm = doc["accessors"][skin["inverseBindMatrices"]]
    assert (ibm["type"], ibm["componentType"], ibm["count"]) == ("MAT4", 5126, 9)
    (clip,) = doc["animations"]
    assert clip["name"] == "test"
    assert {s["interpolation"] for s in clip["samplers"]} == {"LINEAR"}
    assert len({s["input"] for s in clip["samplers"]}) == 1  # one key time accessor for every bone
    assert [(c["target"]["node"], c["target"]["path"]) for c in clip["channels"]] == [(i, "rotation")
                                                                                      for i in range(1, 10)]
    times = doc["accessors"][clip["samplers"][0]["input"]]
    assert (times["min"], times["max"], times["count"]) == ([0.0], [38.0], 39)
    for prim in doc["meshes"][0]["primitives"]:
        joints = doc["accessors"][prim["attributes"]["JOINTS_0"]]
        weights = doc["accessors"][prim["attributes"]["WEIGHTS_0"]]
        assert (joints["type"], joints["componentType"]) == ("VEC4", 5121)
        assert (weights["type"], weights["componentType"]) == ("VEC4", 5126)
    # Neither the inverse bind matrices nor the clip's keys are vertex data, so their views name no target.
    data = [skin["inverseBindMatrices"], clip["samplers"][0]["input"]] + [s["output"] for s in clip["samplers"]]
    assert all("target" not in doc["bufferViews"][doc["accessors"][a]["bufferView"]] for a in data)


def test_the_figure_passes_the_validator_without_warnings(workspace):
    r, _ = _built(workspace)
    (report,) = validate_glbs([workspace / r["bundle"] / "figure.glb"])
    assert report["errors"] == 0 and report["warnings"] == 0, report


def test_each_inverse_bind_matrix_undoes_its_bone_at_rest(workspace):
    _, b = _built(workspace)
    for w, ibm in zip(worlds(b.skin.bones), b.skin.ibm):
        assert np.allclose(np.asarray(ibm, np.float64) @ w, np.eye(4), atol=1e-6)


def test_the_clips_first_moment_is_the_bind_pose(workspace):
    """Its rest keys are the bone nodes' own turns, exactly, so at 0 s every vertex is where the mesh holds it."""
    _, b = _built(workspace)
    for i, bone in enumerate(b.skin.bones):
        assert np.array_equal(b.skin.rotations[i, 0], np.asarray(bone.rotation, np.float32)), bone.name
    for p in b.levels[0][1]:
        assert np.abs(posed(p, b.skin, 0.0) - p.positions).max() < 1e-6


def _turn_between(rest, key) -> np.ndarray:
    """rest^-1 (x) key, as (x, y, z, w) with w >= 0: the turn in the bone's own frame."""
    inv = np.array([-rest[0], -rest[1], -rest[2], rest[3]], dtype=np.float64)
    q = qmul(inv, np.asarray(key, np.float64))
    return q if q[3] >= 0 else -q


def test_the_clip_bends_one_bone_at_a_time_through_its_roles_range(workspace):
    """Bone i is at the top of its range at 4i+1 s and the bottom at 4i+3 s, about its own X; the others rest.
    At 4n+1 s every bone turns 20 degrees about (1, 0.5, 0.25) in its own frame (glTF's (1, 0.25, -0.5))."""
    _, b = _built(workspace)
    side = b.sidecar["skeleton"]
    clip, n = side["clip"], len(BONES)
    assert clip["keys_s"] == [float(t) for t in range(4 * n + 3)] and clip["duration_s"] == 4.0 * n + 2
    assert clip["samples_s"] == sorted([4.0 * i + 1 for i in range(n)] + [4.0 * i + 3 for i in range(n)]
                                       + [4.0 * n + 1])
    assert clip["duration_s"] not in clip["samples_s"]  # a looping player wraps at the last key
    rot = b.skin.rotations.astype(np.float64)
    for i, entry in enumerate(side["bones"]):
        low, high = clip_range(entry.get("role"))
        assert clip["ranges"][entry["name"]] == [low, high]
        rest = rot[i, 0]
        for k in range(4 * n + 3):
            turn = _turn_between(rest, rot[i, k])
            if k == 4 * i + 1:
                want = about((1, 0, 0), high)
            elif k == 4 * i + 3:
                want = about((1, 0, 0), low)
            elif k == 4 * n + 1:
                want = about(TO_GLTF @ np.asarray(COMBINED_AXIS), COMBINED_DEG)
            else:
                want = np.array([0.0, 0.0, 0.0, 1.0])
            assert np.allclose(turn, want if want[3] >= 0 else -want, atol=2e-6), (entry["name"], k)
    # The knee's range bends it, and the shin with no role would take the plain range.
    assert clip["ranges"]["shin_l"] == list(clip_range("left_lower_leg")) != list(NO_ROLE_RANGE)


def test_a_bone_without_a_role_takes_the_plain_range(workspace):
    (workspace / "programs" / "tail.gw.py").write_text(
        "from greenware import Asset, tube\n\nPARAMS = {}\n\n\ndef build(p):\n"
        "    a = Asset(\"tail\")\n    root = a.bone(\"root\", length=0.2)\n"
        "    tip = a.bone(\"tip\", on=root, length=0.2)\n"
        "    a.part(tube(0.2, radius=0.03), group=\"base\", material=\"cloth\", on=root)\n"
        "    a.part(tube(0.2, radius=0.03), group=\"tip\", material=\"cloth\", on=tip)\n    return a\n",
        encoding="utf-8")
    _, b = _built(workspace, "programs/tail.gw.py")
    sk = b.sidecar["skeleton"]
    assert all("role" not in e for e in sk["bones"])
    assert sk["clip"]["ranges"] == {"root": list(NO_ROLE_RANGE), "tip": list(NO_ROLE_RANGE)}


def _weights(p, n: int) -> np.ndarray:
    """A primitive's weights as a (vertices, bones) table."""
    w = np.zeros((len(p.positions), n))
    for k in range(p.joints.shape[1]):
        np.add.at(w, (np.arange(len(w)), p.joints[:, k].astype(int)), p.weights[:, k].astype(np.float64))
    return w


def test_weights_are_whole_255ths_at_most_four_a_vertex(workspace):
    _, b = _built(workspace)
    for p in b.levels[0][1]:
        k = p.weights.astype(np.float64) * 255.0
        assert np.allclose(k, np.rint(k), atol=1e-4)
        assert set(np.rint(k).sum(axis=1).astype(int)) == {255}
        used = p.weights > 0
        assert used.sum(axis=1).max() <= 4
        assert np.all(p.joints[~used] == 0)  # an unused slot holds bone 0 at weight 0
        for row, mask in zip(p.joints, used):
            assert len(set(row[mask].tolist())) == mask.sum()  # no bone twice


def test_a_knee_shares_its_vertices_half_and_half_and_stays_closed(workspace):
    """On the knee's plane the thigh and the shin share each vertex half and half (128/127, by largest remainder
    and bone order); the shin's ring there and the thigh's end coincide, and get the same weights, so the knee
    stays closed in every pose."""
    _, b = _built(workspace)
    hand = _figure_by_hand()
    knee = hand["shin_l"]["head"]
    normal = _unit(hand["thigh_l"]["axes"][:, 2] + hand["shin_l"]["axes"][:, 2])
    thigh, shin = BONES.index("thigh_l"), BONES.index("shin_l")
    seen: dict[tuple, tuple] = {}
    on_plane = 0
    for p in b.levels[0][1]:
        pos = from_gltf(np.asarray(p.positions, np.float64))
        w = _weights(p, len(BONES))
        d = (pos - knee) @ normal
        plane = np.abs(d) < 1e-6
        on_plane += int(plane.sum())
        for row in w[plane]:
            assert sorted(np.rint(row[[thigh, shin]] * 255).astype(int).tolist()) == [127, 128], row
        for place, row in zip(np.round(pos, 6), np.rint(w * 255).astype(int)):
            key = tuple(place)
            assert seen.setdefault(key, tuple(row)) == tuple(row), key  # coincident vertices, the same weights
    assert on_plane > 0
    for t in b.sidecar["skeleton"]["clip"]["samples_s"]:
        moved = {}
        for p in b.levels[0][1]:
            for place, q in zip(np.round(from_gltf(np.asarray(p.positions, np.float64)), 6),
                                posed(p, b.skin, t)):
                assert np.allclose(moved.setdefault(tuple(place), q), q, atol=1e-9), t


def test_the_left_leg_does_not_pull_the_right_of_the_pelvis(workspace):
    _, b = _built(workspace)
    thigh = BONES.index("thigh_l")
    for p in b.levels[0][1]:
        pos = from_gltf(np.asarray(p.positions, np.float64))
        w = _weights(p, len(BONES))
        assert np.all(w[pos[:, 0] < 0, thigh] == 0)


def test_check_passes_and_names_the_bone_that_moved(workspace):
    r, _ = _built(workspace)
    ok = three_ways("check", bundle=r["bundle"])
    assert ok["ok"] is True, ok
    moved = sdk("check", bundle=r["bundle"], params={"height": 1.1})
    assert moved["ok"] is False
    assert {"shin_l", "head"} <= {m.get("node") for m in moved["moved"] if m["value"] == "place"}, moved["moved"]


def test_a_taller_figure_moves_its_bones_with_it(workspace):
    _, b = _built(workspace, params={"height": 1.5})
    hand = _figure_by_hand(1.5)
    for entry in b.sidecar["skeleton"]["bones"]:
        assert np.allclose(entry["head"], hand[entry["name"]]["head"], atol=1e-6), entry["name"]


def test_roblox_refuses_a_skinned_asset_three_ways(workspace):
    r, _ = _built(workspace)
    got = three_ways("roblox", bundle=r["bundle"])
    assert got["error"]["code"] == "ROBLOX_UNSUPPORTED", got


REFUSED = {
    "twice": ('    a.bone("Hips", on=hips, length=0.1)\n', "PROGRAM_FAILED", "already named Hips"),
    "selfname": ('    a.bone("selfname", on=hips)\n', "PROGRAM_FAILED", "the asset's own name"),
    "tworoots": ('    a.bone("other")\n', "PROGRAM_FAILED", "already the root"),
    "onpart": ('    a.bone("x", on=body)\n', "PROGRAM_FAILED", "not a part"),
    "nowhere": ('    a.bone("x", on=hips, toward=(0, 0, 0))\n', "PROGRAM_FAILED", "toward must not be (0, 0, 0)"),
    "backward": ('    a.bone("x", on=hips, length=-0.1)\n', "PROGRAM_FAILED", "length must be"),
    "tailrole": ('    a.bone("x", on=hips, role="tail")\n', "PROGRAM_FAILED", "not a humanoid role"),
    "tworoles": ('    a.bone("x", on=hips, role="spine")\n    a.bone("y", on=hips, role="spine")\n',
                 "PROGRAM_FAILED", "already given"),
    "stray": ('    a.part(box(0.1, 0.1, 0.1), group="loose", material="cloth")\n', "BAD_RECORD", "is on no bone"),
    "grown": ('    a.part(tube(0.1, radius=0.01), group="grown", material="cloth", on=hips, along=0.5)\n',
              "PROGRAM_FAILED", "on a bone, place the part with at="),
    "hinged": ('    a.part(box(0.1, 0.1, 0.1), group="lid", material="cloth", on=body, moves=hinge("x", (-10, 10)))\n',
               "BAD_RECORD", "moving parts in an asset with bones are not built yet"),
    "farther": ('    a.levels(2)\n', "BAD_RECORD", "far levels for an asset with bones"),
}

BONE_FEATURES = {
    "socket": '    a.attach("grip", on=body)\n',
    "solid": '    a.collision(["body"], shape="box")\n',
}


def _skeleton_program(workspace, name, body):
    (workspace / "programs" / f"{name}.gw.py").write_text(
        "from greenware import Asset, box, hinge, tube\n\nPARAMS = {}\n\n\ndef build(p):\n"
        f"    a = Asset(\"{name}\")\n    hips = a.bone(\"hips\", length=0.2)\n"
        "    body = a.part(box(0.2, 0.1, 0.2), group=\"body\", material=\"cloth\", on=hips)\n"
        f"{body}    return a\n", encoding="utf-8")
    return f"programs/{name}.gw.py"


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_each_unsound_skeleton_is_refused_three_ways(workspace, name):
    body, code, words = REFUSED[name]
    got = three_ways("build", program=_skeleton_program(workspace, name, body))
    assert got["error"]["code"] == code and words in got["error"]["message"], got


@pytest.mark.parametrize("name", sorted(BONE_FEATURES))
def test_original_bone_attachment_and_collision(workspace, name):
    got = three_ways("build", program=_skeleton_program(workspace, name, BONE_FEATURES[name]))
    assert "error" not in got, got
    bundle = read_bundle(workspace / got["bundle"])
    if name == "socket":
        socket, = doc_nodes(bundle.levels[0][0])
        assert (socket.name, socket.parent) == ("socket_grip", "hips")
    else:
        shape, = bundle.sidecar["gameplay"]["collision"]
        assert (shape["shape"], shape["bone"]) == ("box", "hips")


def test_boneless_assets_keep_the_first_and_second_identity_forms(workspace):
    """Bones bring the third form; a box and a cabinet keep theirs, which test_fingerprint pins."""
    from greenware.bundle.ids import fingerprint

    _, b = _built(workspace)
    assert b.skin is not None
    for program in ("programs/box.gw.py", "programs/cabinet.gw.py"):
        r, other = _built(workspace, program)
        assert other.skin is None and "skeleton" not in other.sidecar
        assert r["fingerprint"] == fingerprint([prims for _, prims in other.levels], other.sidecar,
                                               nodes=doc_nodes(other.levels[0][0]))


def test_the_combined_pose_turns_every_bone_off_its_rest(workspace):
    """At 4n+1 s no bone rests, so every vertex not on the root moves."""
    _, b = _built(workspace)
    n = len(BONES)
    for p in b.levels[0][1]:
        moved = np.linalg.norm(posed(p, b.skin, 4.0 * n + 1) - p.positions, axis=1)
        assert moved.max() > 0.01


FIGURE_PINNED = "a7e4ffc2a81049e401a6a6ad0357a979963bd32df8dc2e7e2af8d6066282cd0b"


def test_the_figure_is_pinned(workspace):
    assert sdk("build", program=FIGURE)["fingerprint"] == FIGURE_PINNED
