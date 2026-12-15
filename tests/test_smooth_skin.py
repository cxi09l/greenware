"""M2-01: smooth skin weights from libigl, and hard gear rigid on one bone.

`asset.skin(groups, smooth=True)` weights the groups by bounded biharmonic weights solved along their surface (with
no groups, every group not named in another call); `asset.skin(group, rigid=bone)` puts every vertex of the group on
that one bone, weight 1. Groups named nowhere keep the joint-planes rule, which stays the default, the fallback and the
reference here. Smooth weights need the optional extra 'skin' (libigl); without it a program that asks for them is
refused, and nothing else changes.

The skier (tests/fixtures/skin_skier.gw.py) has a leg authored as one skin from the hip to the ankle, weighted smoothly,
and a boot that sits on the shin over the ankle, rigid on the foot; its right side is the left mirrored."""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from greenware.bundle.frame import from_gltf, to_gltf
from greenware.bundle.pose import posed, skinning
from greenware.bundle.read import read_bundle
from helpers.three_ways import every_route, sdk

ROOT = Path(__file__).resolve().parents[1]
SKIER = "programs/skin_skier.gw.py"
SKIER_SOURCE = (ROOT / "tests/fixtures/skin_skier.gw.py").read_text(encoding="utf-8")
BONES = ["hips", "spine", "head", "thigh_L", "shin_L", "foot_L", "thigh_R", "shin_R", "foot_R"]
MIRROR = np.diag([-1.0, 1.0, 1.0])
HAS_IGL = importlib.util.find_spec("igl") is not None
needs_igl = pytest.mark.skipif(not HAS_IGL, reason="smooth skin weights need the optional extra 'skin' (libigl)")


def _skier(workspace, params: dict | None = None):
    Path(SKIER).write_text(SKIER_SOURCE, encoding="utf-8")
    r = sdk("build", program=SKIER, params=params or {})
    assert "error" not in r, r
    return r, read_bundle(workspace / r["bundle"])


def _all(b):
    """Every vertex at rest in the program's frame, its bones and weights, and its material, over the primitives."""
    prims = b.levels[0][1]
    rest = np.concatenate([from_gltf(np.asarray(p.positions, np.float64)) for p in prims])
    joints = np.concatenate([np.asarray(p.joints, np.int64) for p in prims])
    weights = np.concatenate([np.asarray(p.weights, np.float64) for p in prims])
    material = np.concatenate([[p.material] * len(p.positions) for p in prims])
    return prims, rest, joints, weights, material


def _posed(b, t: float) -> np.ndarray:
    return np.concatenate([from_gltf(posed(p, b.skin, t)) for p in b.levels[0][1]])


def _sample(bone: str, top: bool = True) -> float:
    """The test clip's moment at the top (or the bottom) of this bone's range."""
    return 4.0 * BONES.index(bone) + (1.0 if top else 3.0)


def _leg(rest: np.ndarray, material: np.ndarray, side: float = 1.0) -> np.ndarray:
    """The left (or right) leg's skin: cloth below the pelvis, off the middle."""
    return (material == "cloth") & (side * rest[:, 0] > 0.02) & (rest[:, 2] < 0.86)


# Without the extra, and in every build: what must not change.

def test_importing_greenware_does_not_import_libigl():
    code = "import sys, greenware, greenware.geom; print(sorted(k for k in sys.modules if k.split('.')[0] == 'igl'))"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0 and out.stdout.strip() == "[]", (out.stdout, out.stderr)


_FORBIDDEN = ("igl.copyleft", "igl.restricted", "igl.triangle")  # TetGen (AGPL-3.0), CGAL, Triangle: never


def _imports(tree: ast.AST) -> list[str]:
    """Every module a file names in an import, an import from, or an import_module("...") call."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            out += [node.module] + [f"{node.module}.{a.name}" for a in node.names]
        elif (isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in
              ("import_module", "__import__") and node.args and isinstance(node.args[0], ast.Constant)
              and isinstance(node.args[0].value, str)):
            out.append(node.args[0].value)
    return out


def test_no_file_of_greenware_imports_libigls_copyleft_or_restricted_modules():
    files = sorted((ROOT / "src/greenware").rglob("*.py"))
    assert len(files) > 50
    found = [(str(f.relative_to(ROOT)), m) for f in files for m in _imports(ast.parse(f.read_bytes()))
             if m.startswith(_FORBIDDEN)]
    assert found == []
    # The check itself sees each way of writing it.
    for text in ("import igl.copyleft.tetgen", "from igl import copyleft", "from igl.restricted import triangle",
                 "importlib.import_module('igl.triangle')"):
        assert any(m.startswith(_FORBIDDEN) for m in _imports(ast.parse(text))), text


def test_smooth_weights_without_the_extra_are_refused_naming_it(workspace, monkeypatch):
    monkeypatch.setitem(sys.modules, "igl", None)  # as if libigl were not installed: `import igl` fails
    Path(SKIER).write_text(SKIER_SOURCE, encoding="utf-8")
    r = sdk("build", program=SKIER)
    err = r["error"]
    assert err["code"] == "MISSING_PACKAGE", r
    assert "extra 'skin'" in err["message"] and "libigl" in err["message"], err
    assert f'uv pip install --python "{sys.executable}" "libigl>=2.6"' in err["next"], err
    # Rigid gear alone needs no extra, and the joint-planes skier builds as ever.
    assert "error" not in sdk("build", program=SKIER, params={"skin": "joint-planes"})


def test_an_asset_that_asks_nothing_keeps_the_joint_planes_rule_and_its_sidecar(workspace):
    _, b = _skier(workspace, {"skin": "joint-planes"})
    assert b.sidecar["skeleton"]["weights"] == {"rule": "joint-planes-1", "blend": 0.25}
    recipe = json.loads((b.path / "skin_skier.recipe.json").read_text(encoding="utf-8"))
    assert "libigl" not in recipe["toolchain"]["packages"] and "pytetwild" not in recipe["toolchain"]["packages"]


# The refusals: each names the group, the bone and the next step.

REFUSALS = [
    ('a.skin("boot_L", rigid=bone["foot_L"])\n    a.skin("boot_L", rigid=bone["shin_L"])',
     "skin: group boot_L is rigid on two bones, foot_L and shin_L. A rigid group follows one bone: keep one, or "
     "split the group in two"),
    ('a.skin("boot_L", rigid="toe_L")',
     "skin: group boot_L is rigid on bone toe_L, which the asset does not have. Name one of its bones: hips, spine, "
     "head, thigh_L, shin_L, foot_L, thigh_R, shin_R, foot_R"),
    ('a.skin("boot_L", rigid=bone["foot_L"])\n    a.skin(["leg", "boot_L"], smooth=True)',
     "skin: group boot_L is asked to be both rigid on foot_L and smooth. Choose one: rigid for hard gear, smooth for "
     "what bends"),
    ('a.skin("sock", smooth=True)',
     "skin: the asset has no group 'sock'. Name one it has: body, head, leg, foot, boot_L, boot_R"),
    ('a.skin(smooth=True)\n    a.skin(smooth=True)',
     "skin: smooth weights for the whole asset are asked for twice. Ask once"),
]


@pytest.mark.parametrize(("calls", "message"), REFUSALS)
def test_a_conflicting_skin_request_is_refused(workspace, calls, message):
    text = SKIER_SOURCE.replace('    if p.skin != "joint-planes":\n        a.skin("leg", smooth=True)',
                                "    " + calls)
    text = text.replace('            a.skin(f"boot_{side}", rigid=foot)', "            pass")
    assert text != SKIER_SOURCE
    Path(SKIER).write_text(text, encoding="utf-8")
    r = sdk("build", program=SKIER)
    assert r["error"]["code"] == "BAD_RECORD" and message in r["error"]["message"], r


def test_smooth_weights_with_no_bones_are_refused(workspace):
    Path("programs/crate_skin.gw.py").write_text(
        'from greenware import Asset, box\nPARAMS = {}\n\ndef build(p):\n    a = Asset("crate_skin")\n'
        '    a.part(box(1, 1, 1), group="crate", material="wood")\n    a.skin("crate", smooth=True)\n    return a\n',
        encoding="utf-8")
    r = sdk("build", program="programs/crate_skin.gw.py")
    assert r["error"]["code"] == "BAD_RECORD", r
    assert ("skin: the asset has no bones, so there is nothing to weight its groups to. Add bones with asset.bone() "
            "and put the parts on them, or take out the skin() call") in r["error"]["message"], r


@pytest.mark.parametrize(("call", "words"), [
    ('a.skin("crate")', "skin() takes smooth=True or rigid=bone, one of them"),
    ('a.skin("crate", smooth=True, rigid="x")', "skin() takes smooth=True or rigid=bone, one of them"),
    ('a.skin(3, smooth=True)', "skin() takes a group's name, or a list of them"),
    ('a.skin("crate", rigid=4)', "skin(rigid=) takes a bone this asset made with bone(), or a bone's name"),
])
def test_a_skin_call_that_says_neither_or_both_is_refused_in_the_program(workspace, call, words):
    Path("programs/crate_skin.gw.py").write_text(
        'from greenware import Asset, box\nPARAMS = {}\n\ndef build(p):\n    a = Asset("crate_skin")\n'
        f'    a.part(box(1, 1, 1), group="crate", material="wood")\n    {call}\n    return a\n', encoding="utf-8")
    r = sdk("build", program="programs/crate_skin.gw.py")
    assert words in r["error"]["message"], r


# The skier, with the extra.

@needs_igl
def test_every_vertex_has_at_most_four_influences_summing_to_one(workspace):
    _, b = _skier(workspace)
    _, rest, joints, weights, material = _all(b)
    assert joints.shape[1] == 4 and np.all(weights >= 0)
    whole = np.round(weights * 255.0)
    assert np.all(np.abs(weights * 255.0 - whole) < 1e-4)  # whole 255ths
    assert np.all(whole.sum(axis=1) == 255)  # each vertex's influences sum to exactly one
    leg = _leg(rest, material)
    # The smooth leg blends: many of its vertices lean on two bones (the hip and the knee blends do not overlap).
    counts = (weights[leg] > 0).sum(axis=1)
    assert (counts >= 2).sum() > 100 and (counts == 1).sum() > 100, np.bincount(counts)


@needs_igl
def test_the_sidecar_and_recipe_say_how_each_group_was_weighted(workspace):
    _, b = _skier(workspace)
    w = b.sidecar["skeleton"]["weights"]
    assert w["rule"] == "joint-planes-1" and w["blend"] == 0.25
    assert w["groups"] == {"leg": {"rule": "smooth"}, "boot_L": {"rule": "rigid", "bone": "foot_L"},
                           "boot_R": {"rule": "rigid", "bone": "foot_R"}}
    assert w["smooth"] == {"solver": "bbw-surface-1", "max_iter": 100, "step": 0.0001, "pieces": 2,
                           "joint_planes_pieces": 0, "held": w["smooth"]["held"]} and w["smooth"]["held"] > 500
    recipe = json.loads((b.path / "skin_skier.recipe.json").read_text(encoding="utf-8"))
    from importlib import metadata

    assert recipe["toolchain"]["packages"]["libigl"] == metadata.version("libigl")
    assert "pytetwild" not in recipe["toolchain"]["packages"]  # measured and not taken: see draw/smooth.py


@needs_igl
def test_the_boot_has_one_influence_of_one_on_its_foot(workspace):
    _, b = _skier(workspace)
    _, rest, joints, weights, material = _all(b)
    boots = material == "boots"
    assert boots.sum() >= 32
    assert np.all(weights[boots, 0] == 1.0) and np.all(weights[boots, 1:] == 0.0)
    want = np.where(rest[boots, 0] > 0, BONES.index("foot_L"), BONES.index("foot_R"))
    assert np.array_equal(joints[boots, 0], want)


def _bone_moves(b, t: float, bone: str, rest: np.ndarray) -> np.ndarray:
    """Where one bone's own transform at `t` takes these rest points (program frame)."""
    m = skinning(b.skin, t)[BONES.index(bone)]
    g = to_gltf(rest)
    return from_gltf(g @ m[:3, :3].T + m[:3, 3])


@needs_igl
def test_the_boot_stays_rigid_on_its_foot_while_the_leg_under_it_flexes(workspace):
    """At the top and bottom of the knee's and the ankle's ranges, and in the pose that turns every bone at once,
    every boot vertex is where the foot's own transform takes it (to a micrometre), though the boot sits on the
    shin; the leg's skin under the boot's top moves otherwise. The joint-planes skier is the reference: there the
    same boot bends with the ankle by centimetres."""
    _, b = _skier(workspace)
    _, rest, _, _, material = _all(b)
    boot = (material == "boots") & (rest[:, 0] > 0)
    combined = 4.0 * len(BONES) + 1.0
    times = [_sample("shin_L"), _sample("shin_L", False), _sample("foot_L"), _sample("foot_L", False), combined]
    for t in times:
        at = _posed(b, t)
        assert np.abs(at[boot] - _bone_moves(b, t, "foot_L", rest[boot])).max() < 1e-6, t
    _, ref = _skier(workspace, {"skin": "joint-planes"})
    _, rest_r, _, _, material_r = _all(ref)
    boot_r = (material_r == "boots") & (rest_r[:, 0] > 0)
    t = _sample("foot_L")
    off = np.abs(_posed(ref, t)[boot_r] - _bone_moves(ref, t, "foot_L", rest_r[boot_r])).max()
    assert off > 0.02, off  # the joint-planes boot bends with the ankle: the rigid one does not


def _knee_closeness(b, t: float) -> tuple[float, int]:
    """At moment t, how near the knee's skin comes to the leg's bones, as a share of how far it is at rest: the
    least, over the left leg's vertices within 12 cm of the knee, of (distance to the thigh and shin, posed) over
    (distance at rest). 1 is no squeeze; 0 is the skin collapsed onto the bone."""
    _, rest, _, _, material = _all(b)
    side = b.sidecar["skeleton"]["bones"]
    head = {e["name"]: np.asarray(e["head"]) for e in side}
    length = {e["name"]: e["length"] for e in side}
    axis = {e["name"]: np.asarray(e["axes"][2]) for e in side}

    def seg(p, h, d, n):
        along = np.clip((p - h) @ d, 0.0, n)
        return np.linalg.norm(p - h - along[:, None] * d, axis=1)

    def dist(p, moved):
        out = []
        for name in ("thigh_L", "shin_L"):
            h = head[name] if not moved else _bone_moves(b, t, name, head[name][None])[0]
            tail = head[name] + axis[name] * length[name]
            e = tail if not moved else _bone_moves(b, t, name, tail[None])[0]
            out.append(seg(p, h, (e - h) / length[name], length[name]))
        return np.minimum(*out)

    knee = _leg(rest, material) & (np.linalg.norm(rest - head["shin_L"], axis=1) < 0.12)
    ratio = dist(_posed(b, t)[knee], True) / dist(rest[knee], False)
    return float(ratio.min()), int(knee.sum())


@needs_igl
def test_the_smooth_knee_keeps_its_shape_better_than_the_joint_planes(workspace):
    """At the top of the knee's range (110 degrees), the joint-planes leg's skin collapses to within a few per cent of
    the bone at the inside of the knee; the smooth leg's stays at least a quarter of its rest distance away, and at 60
    degrees of bend more than half. Measured on this skier: smooth 0.32 and 0.71, joint planes 0.02 and 0.03."""
    _, smooth = _skier(workspace)
    _, planes = _skier(workspace, {"skin": "joint-planes"})
    top = _sample("shin_L")
    s_top, n = _knee_closeness(smooth, top)
    p_top, _ = _knee_closeness(planes, top)
    assert n >= 100
    assert s_top >= 0.25 and s_top > 4 * p_top, (s_top, p_top)
    # 60 degrees: between the key before the top (rest) and the top (110 degrees), slerped as an engine does.
    s_mid, _ = _knee_closeness(smooth, top - 1.0 + 60.0 / 110.0)
    assert s_mid >= 0.5, s_mid


@needs_igl
def test_weights_respect_the_skeleton(workspace):
    """No vertex on one side takes weight from the other side's bones, and the smooth leg leans only on the hips and
    its own leg's bones."""
    _, b = _skier(workspace)
    _, rest, joints, weights, material = _all(b)
    names = np.asarray(BONES)
    for side, other in ((1.0, "_R"), (-1.0, "_L")):
        on_side = side * rest[:, 0] > 0.02
        took = names[joints[on_side]][weights[on_side] > 0]
        assert not any(n.endswith(other) for n in took), sorted(set(took))
    leg = _leg(rest, material)
    assert set(names[joints[leg]][weights[leg] > 0]) <= {"hips", "thigh_L", "shin_L", "foot_L"}


@needs_igl
def test_a_rerun_is_the_same_bytes(workspace):
    a, _ = _skier(workspace)
    first = {p.name: p.read_bytes() for p in (workspace / a["bundle"]).iterdir() if p.is_file()}
    b, _ = _skier(workspace)
    second = {p.name: p.read_bytes() for p in (workspace / b["bundle"]).iterdir() if p.is_file()}
    assert first.keys() == second.keys()
    assert [n for n in first if first[n] != second[n]] == []


@needs_igl
def test_the_right_side_has_the_mirror_of_the_lefts_weights(workspace):
    """The right leg and boot, mirrored from the left with geom.mirror_mesh and weighted directly, hold the mirror of
    the left's weights: each right vertex's influences are its mirror partner's, moved to the paired bones. The same
    as M1-52's mirror_mesh(bones=, joints=, weights=) makes of the left's weights, so no other call is needed."""
    from greenware import geom

    _, b = _skier(workspace)
    _, rest, joints, weights, material = _all(b)
    mirrored = rest @ MIRROR
    d = np.abs(mirrored[:, None, :] - rest[None, :, :]).max(axis=2)
    partner = d.argmin(axis=1)
    assert d[np.arange(len(rest)), partner].max() < 1e-6, "the skier is not symmetric"

    def table(j, w):
        return [{BONES[int(x)]: float(y) for x, y in zip(js, ws) if y > 0} for js, ws in zip(j, w)]

    left = np.flatnonzero(rest[:, 0] > 0.02)
    mj, mw = geom.mirror_mesh(rest[left], np.zeros((0, 3), np.uint32), bones=BONES, joints=joints[left],
                              weights=weights[left])[-2:]
    assert table(mj, mw) == table(joints[partner[left]], weights[partner[left]])


@needs_igl
def test_smooth_weights_for_the_whole_asset_leave_the_named_groups_as_named(workspace):
    """skin(smooth=True) with no groups weights every group not named elsewhere smoothly: here the body, head, legs
    and feet, but each boot stays rigid. The body's pelvis box (eight corners, each near both the hips and a thigh)
    and its coarse tube hold no bone, so they keep the joint planes; the sidecar counts them and the build warns,
    naming the group and the parts. The hip itself is proved on the torso, one connected surface."""
    text = SKIER_SOURCE.replace('a.skin("leg", smooth=True)', "a.skin(smooth=True)")
    Path(SKIER).write_text(text, encoding="utf-8")
    r = sdk("build", program=SKIER)
    assert "error" not in r, r
    b = read_bundle(workspace / r["bundle"])
    w = b.sidecar["skeleton"]["weights"]
    assert w["groups"] == {"body": {"rule": "smooth"}, "head": {"rule": "smooth"}, "leg": {"rule": "smooth"},
                           "foot": {"rule": "smooth"}, "boot_L": {"rule": "rigid", "bone": "foot_L"},
                           "boot_R": {"rule": "rigid", "bone": "foot_R"}}
    assert w["smooth"]["joint_planes_pieces"] >= 1, w
    assert w["smooth"]["joint_planes_parts"] == {"body": [0, 1]}, w  # the pelvis box and the torso tube: no rings
    said = [x for x in r["warnings"] if x.startswith("skin: ")]
    assert said == ["skin: group body asked for smooth weights, but parts 0, 1 kept the joint-planes rule: no vertex "
                    "there lies along the middle of a bone, outside the joints' blend bands, so the solve held "
                    "nothing; give the part rings along its bones (a mesh, or a sweep), or name its group rigid on a "
                    "bone"], r["warnings"]
    _, _, _, weights, material = _all(b)
    assert np.all(weights[material == "boots", 0] == 1.0)


@needs_igl
def test_the_skier_builds_alike_three_ways(workspace):
    Path(SKIER).write_text(SKIER_SOURCE, encoding="utf-8")
    r = every_route("build", program=SKIER)
    assert r["asset"] == "skin_skier" and r["parts"] == 11, r


def test_the_digest_script_prints_the_skiers_joints_and_weights():
    """scripts/skin_digest.py, for comparing the stored weights on Windows and the Linux test machine: it builds the skier in
    memory and prints one digest of its joints and weights, with the versions it ran on."""
    if not HAS_IGL:
        pytest.skip("smooth skin weights need the optional extra 'skin' (libigl)")
    out = subprocess.run([sys.executable, str(ROOT / "scripts/skin_digest.py")], capture_output=True, text=True,
                         timeout=600)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert len(got["joints_weights_sha256"]) == 64 and got["vertices"] > 1000, got
    assert got["libigl"] and got["python"], got
    assert hashlib.sha256(b"").hexdigest() != got["joints_weights_sha256"]


# Review round 1 (M2-01): the hip, the refusal's command, the solve's checks, collision on rigid gear.

TORSO_SOURCE = (ROOT / "tests/fixtures/skin_torso.gw.py").read_text(encoding="utf-8")
TORSO_BONES = ["hips", "spine", "thigh_L", "shin_L", "thigh_R", "shin_R"]
JUMP_PER_M = 25.0  # a bone's weight may change by at most 0.025 across a 1 mm edge: a whole change takes 40 mm or more
STRETCH = 2.0  # no edge more than doubles in length when a thigh, or both, turns 60 degrees
_BUILT: dict = {}


def _stored(name: str, source: str) -> dict:
    """A fixture built in memory: its stored vertices (program frame), triangles, dense weights, skin and sidecar."""
    if name not in _BUILT:
        from greenware.bundle.skin import make_skin
        from greenware.ops.build import build_bundle
        from helpers.skin_measure import dense

        Path(f"programs/{name}.gw.py").write_text(source, encoding="utf-8")
        record, levels, bundle = build_bundle(f"programs/{name}.gw.py")
        prims = levels[0].primitives
        start = np.cumsum([0] + [len(p.mesh.positions) for p in prims])
        _BUILT[name] = {
            "names": [b.name for b in record.bones],
            "rest": np.concatenate([p.mesh.positions for p in prims]).astype(np.float32).astype(np.float64),
            "tri": np.concatenate([np.asarray(p.mesh.indices, np.int64).reshape(-1, 3) + s
                                   for p, s in zip(prims, start)]),
            "full": dense(np.concatenate([p.mesh.joints for p in prims]),
                          np.concatenate([p.mesh.weights for p in prims]), len(record.bones)),
            "skin": make_skin(record),
            "sidecar": bundle["sidecar"],
        }
    return _BUILT[name]


FIXTURES = [("skin_skier", SKIER_SOURCE), ("skin_torso", TORSO_SOURCE)]


@needs_igl
@pytest.mark.parametrize(("name", "source"), FIXTURES)
def test_no_bones_weight_jumps_across_an_edge(workspace, name, source):
    """Where two bones' held regions meet, the solve leaves a free band between them, at a branch too (the hips and
    both thighs), so no bone's weight jumps across one edge: on each edge the change is at most JUMP_PER_M times its
    length. Before the free bands, a vertex wholly on the hips sat next to one wholly on a thigh, 1.0 across 20 mm."""
    from helpers.skin_measure import edges

    s = _stored(name, source)
    e = edges(s["tri"])
    change = np.abs(s["full"][e[:, 0]] - s["full"][e[:, 1]]).max(axis=1)
    length = np.linalg.norm(s["rest"][e[:, 0]] - s["rest"][e[:, 1]], axis=1)
    k = int(np.argmax(change - JUMP_PER_M * length))
    assert change[k] <= JUMP_PER_M * length[k], (f"{change[k]:.3f} across {length[k] * 1000:.1f} mm at "
                                                 f"{np.round(s['rest'][e[k, 0]], 3)}")


@needs_igl
@pytest.mark.parametrize(("name", "source"), FIXTURES)
@pytest.mark.parametrize("both", [False, True], ids=["one thigh", "both thighs"])
def test_no_edge_stretches_far_when_the_thighs_turn(workspace, name, source, both):
    """With the left thigh turned 60 degrees back, or both, no edge grows past STRETCH times its length at rest.
    Before, the crotch's edges stretched 17 times on the torso."""
    from helpers.skin_measure import posed as turned, worst_stretch

    s = _stored(name, source)
    turns = {s["names"].index("thigh_L"): -60.0}
    if both:
        turns[s["names"].index("thigh_R")] = -60.0
    worst = worst_stretch(s["rest"], s["tri"], turned(s["skin"], s["rest"], s["full"], turns))
    assert worst <= STRETCH, worst


TUCK = 2.4  # a skier's tuck, the thigh flexed forward 90 degrees: measured 2.25 on the torso and 1.84 on the skier


@needs_igl
@pytest.mark.parametrize(("name", "source"), FIXTURES)
@pytest.mark.parametrize("both", [False, True], ids=["one thigh", "both thighs"])
def test_no_edge_stretches_far_in_a_tuck(workspace, name, source, both):
    """A tuck: the left thigh, or both, flexed forward 90 degrees (the knee comes up in front, to +Y). The hip's
    front folds and the back of the seat and the crotch stretch; the worst edge grows to at most TUCK times its rest
    length. Measured on this head: 2.25 on the torso (one thigh; 2.20 with both) and 1.84 on the skier, so the bound
    leaves about 7% for the solver's last bits and small changes to the fixtures. Before the free bands, the torso's
    crotch stretched 17 times at 60 degrees."""
    from helpers.skin_measure import posed as turned, worst_stretch

    s = _stored(name, source)
    turns = {s["names"].index("thigh_L"): 90.0}
    if both:
        turns[s["names"].index("thigh_R")] = 90.0
    at = turned(s["skin"], s["rest"], s["full"], turns)
    knee = np.asarray([e["head"] for e in s["sidecar"]["skeleton"]["bones"] if e["name"] == "shin_L"][0])
    k = int(np.argmin(np.linalg.norm(s["rest"] - knee, axis=1)))
    assert at[k, 1] > s["rest"][k, 1] + 0.3  # forward: the knee swings out in front
    worst = worst_stretch(s["rest"], s["tri"], at)
    assert worst <= TUCK, worst


@needs_igl
def test_the_torsos_centre_and_its_two_sides_agree(workspace):
    """The torso is symmetric. A vertex on the centre plane takes as much from the left thigh as from the right, and
    each vertex's weights are its mirror's with the sides swapped, both within one 255th: the weights are whole
    255ths, and 255 is odd, so an even split can only be 128 and 127. Before, the tie went to the left: a centre
    vertex wholly on thigh_L sat next to one wholly on thigh_R."""
    from helpers.skin_measure import paired_bones, partners

    s = _stored("skin_torso", TORSO_SOURCE)
    full, names = s["full"], s["names"]
    centre = np.flatnonzero(s["rest"][:, 0] == 0.0)
    assert len(centre) > 50
    for left in ("thigh_L", "shin_L"):
        right = left[:-1] + "R"
        gap = np.abs(full[centre, names.index(left)] - full[centre, names.index(right)])
        assert gap.max() <= 1 / 255 + 1e-9, (left, gap.max() * 255)
    mirror = np.abs(full[:, paired_bones(names)] - full[partners(s["rest"])])
    assert mirror.max() <= 1 / 255 + 1e-9, mirror.max() * 255


@needs_igl
def test_the_torsos_hip_is_solved_smooth_with_nothing_falling_back(workspace):
    """The torso is the fixture that proves the hip: one piece, solved whole, no part kept on the joint planes; about
    half its vertices held to a bone, the rest free between them."""
    s = _stored("skin_torso", TORSO_SOURCE)
    sm = s["sidecar"]["skeleton"]["weights"]["smooth"]
    assert sm["pieces"] == 1 and sm["joint_planes_pieces"] == 0 and "joint_planes_parts" not in sm, sm
    assert 0.3 * len(s["rest"]) < sm["held"] < 0.8 * len(s["rest"]), (sm["held"], len(s["rest"]))
    pelvis = (s["rest"][:, 2] > 0.86) & (s["rest"][:, 2] < 1.1)
    assert (s["full"][pelvis] > 0).sum(axis=1).max() >= 3  # the hip blends the hips, the spine and the thighs


@needs_igl
def test_nothing_reaches_a_leg_from_the_other_legs_limb(workspace):
    """A vertex leans only on bones near its leading one in the skeleton: a vertex led by a shin takes nothing from
    the other leg, and a leg's skin more than 0.14 m (twice the thigh's radius) below the crotch takes nothing from
    the other side's bones. The torso's sidecar counts no vertex leaning further than that."""
    s = _stored("skin_torso", TORSO_SOURCE)
    full, rest, names = s["full"], s["rest"], s["names"]
    assert "far" not in s["sidecar"]["skeleton"]["weights"]["smooth"]
    lead = full.argmax(axis=1)
    side = np.array([1 if n.endswith("_L") else -1 if n.endswith("_R") else 0 for n in names])
    crotch = rest[(rest[:, 0] == 0.0) & (rest[:, 2] < 1.0), 2].min()
    for sign in (1, -1):
        other = side == -sign
        shin = lead == names.index("shin_L" if sign == 1 else "shin_R")
        assert full[shin][:, other].max() == 0.0
        low = (sign * rest[:, 0] > 0.0) & (rest[:, 2] < crotch - 0.14)
        assert low.sum() > 500 and full[low][:, other].max() == 0.0


@needs_igl
def test_weight_a_mask_would_take_is_kept_and_the_build_warns(workspace, monkeypatch):
    """A mask may only trim small weights. When a vertex leans more than 2% on a bone over REACH steps from its
    leading bone, the weight is kept, the sidecar counts it, and the build warns, naming the group. Here REACH is
    lowered to one step, so the crotch's even split between the thighs (two steps apart) is such a weight."""
    smooth = importlib.import_module("greenware.draw.smooth")
    monkeypatch.setattr(smooth, "REACH", 1)
    Path("programs/skin_torso.gw.py").write_text(TORSO_SOURCE, encoding="utf-8")
    r = sdk("build", program="programs/skin_torso.gw.py")
    assert "error" not in r, r
    b = read_bundle(workspace / r["bundle"])
    far = b.sidecar["skeleton"]["weights"]["smooth"]["far"]
    assert far["body"]["vertices"] > 10 and far["body"]["share"] > 0.3 and far["body"]["reach"] == 1, far
    said = [x for x in r["warnings"] if x.startswith("skin: group body has ")]
    assert len(said) == 1 and "more than 1 steps from their leading bone" in said[0], r["warnings"]
    _, rest, joints, weights, _ = _all(b)
    centre = (rest[:, 0] == 0.0) & (rest[:, 2] < 0.9)
    names = np.asarray(TORSO_BONES)
    took = {n for row_j, row_w in zip(joints[centre], weights[centre]) for n, w in zip(names[row_j], row_w) if w > 0}
    assert {"thigh_L", "thigh_R"} <= took


@needs_igl
def test_a_solve_that_has_not_settled_is_refused(workspace, monkeypatch):
    """igl.bbw stops at its round limit whether or not it has settled. The solve runs twice, the second from the
    first's answer, and refuses unless nothing moved past 1e-5 (a tenth of the rounding step), each held vertex is
    on its bone and every weight is between 0 and 1. With two rounds it has not settled on the skier's leg."""
    smooth = importlib.import_module("greenware.draw.smooth")
    monkeypatch.setattr(smooth, "MAX_ITER", 2)
    Path(SKIER).write_text(SKIER_SOURCE, encoding="utf-8")
    err = sdk("build", program=SKIER)["error"]
    assert err["code"] == "SKIN_FAILED" and "did not settle" in err["message"], err
    assert "rigid on one bone" in err["next"], err


def test_the_missing_extra_refusal_names_this_pythons_install_command(workspace, monkeypatch):
    """The refusal's next step installs libigl into the very Python that runs Greenware, by its path."""
    import re

    monkeypatch.setitem(sys.modules, "igl", None)
    Path(SKIER).write_text(SKIER_SOURCE, encoding="utf-8")
    nxt = sdk("build", program=SKIER)["error"]["next"]
    assert f'uv pip install --python "{sys.executable}" "libigl>=2.6"' in nxt, nxt
    named = re.search(r'--python "([^"]+)"', nxt).group(1)
    ran = subprocess.run([named, "-c", "import sys; print(sys.executable)"], capture_output=True, text=True,
                         timeout=60)
    assert Path(ran.stdout.strip()).resolve() == Path(sys.executable).resolve()


def _computed(tree) -> list:
    """Imports by a name not written out (nor a module-level constant naming one), and text naming libigl's
    copyleft or restricted parts, in one file's syntax tree."""
    constants = {t.id: n.value.value for n in tree.body if isinstance(n, ast.Assign)
                 and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
                 for t in n.targets if isinstance(t, ast.Name)}
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in (
                "import_module", "__import__"):
            arg = node.args[0] if node.args else None
            if not (isinstance(arg, ast.Constant) or (isinstance(arg, ast.Name) and arg.id in constants)):
                found.append(node.lineno)
            name = arg.value if isinstance(arg, ast.Constant) else constants.get(getattr(arg, "id", ""), "")
            if isinstance(name, str) and name.startswith(_FORBIDDEN):
                found.append(name)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and any(
                w in node.value for w in ("copyleft", "igl.restricted", "igl.triangle")):
            found.append(node.value[:40])
    return found


def test_no_file_of_greenware_imports_a_module_by_a_computed_name():
    """The licence check reads import statements and import_module calls with a written name; a name put together
    at run time (import_module("igl." + name)) would slip past it. So no file imports by a name that is not written
    out, or a module-level constant naming one, and no text in Greenware names libigl's copyleft or restricted
    parts."""
    found = [(str(f.relative_to(ROOT)), x) for f in sorted((ROOT / "src/greenware").rglob("*.py"))
             for x in _computed(ast.parse(f.read_bytes()))]
    assert found == []
    for text in ("import importlib\nname = 'tetgen'\nimportlib.import_module('igl.' + name)",
                 "__import__(f'igl.{part}')", "x = 'igl.copyleft'", "MODULE = 'igl.restricted'\nimport_module(MODULE)"):
        assert _computed(ast.parse(text)), text
    assert not _computed(ast.parse("MODULE = 'greenware._native_x'\nimport_module(MODULE)"))


@needs_igl
def test_a_rigid_groups_collision_box_follows_its_rigid_bone(workspace):
    """The boot's box rides on the foot, the bone the boot is weighted to, not the shin its parts sit on; posed, the
    box still holds the boot's vertices."""
    _, b = _skier(workspace)
    shapes = {s["group"]: s for s in b.sidecar["gameplay"]["collision"]}
    assert shapes["boot_L"]["bone"] == "foot_L" and shapes["boot_R"]["bone"] == "foot_R", shapes
    _, rest, _, _, material = _all(b)
    for t in (_sample("shin_L"), _sample("foot_L"), _sample("foot_L", top=False)):
        box = shapes["boot_L"]
        centre = _bone_moves(b, t, "foot_L", np.asarray(box["center"], np.float64)[None])[0]
        axes = np.asarray(box["axes"], np.float64)
        turned = _bone_moves(b, t, "foot_L", np.vstack([np.zeros(3), axes]))
        axes = turned[1:] - turned[0]
        boot = _posed(b, t)[(material == "boots") & (rest[:, 0] > 0)]
        inside = np.abs((boot - centre) @ axes.T) <= np.asarray(box["size"]) / 2 + 1e-4
        assert inside.all(), t


TAIL = '''import numpy as np

from greenware import Asset, geom, sweep

PARAMS = {"bend": 10}


def build(p):
    a = Asset("tail")
    frames, bones = [], []
    turn = (0, float(np.sin(np.radians(p.bend))), float(np.cos(np.radians(p.bend))))
    for i, toward in enumerate([(0, -1, 0)] + [turn] * 4):  # five bones, each turned `bend` degrees
        frames.append(geom.bone_world_frame(frames[-1] if i else None, at=None if i else (0, 0, 0.5), toward=toward,
                                            parent_length=0.15 if i else 0.0))
        bones.append(a.bone(f"b{i}", on=bones[-1] if i else None, at=None if i else (0, 0, 0.5), toward=toward,
                            length=0.15))
    heads = [f[:3, 3] for f in frames] + [frames[-1][:3, :3] @ (0, 0, 0.15) + frames[-1][:3, 3]]
    inside = np.linalg.inv(frames[0])
    path = geom.rounded_path((inside[:3, :3] @ np.array(heads).T).T + inside[:3, 3], 0.02)
    a.part(sweep(geom.profile_circle(0.04, sides=16), path, crease_deg=45, fold=True, round_ends=0.02),
           group="tail", material="skin", on=bones[0])
    a.skin(smooth=True)
    return a
'''


@needs_igl
def test_a_smooth_sweep_that_turns_over_in_the_test_clip_is_warned_of(workspace):
    """The turn-over check runs on a smooth group's stored weights too, one bone at a time over the test clip. One
    sweep down a five-bone tail, weighted smoothly: with each bone turned 10 degrees (the review's tail, 120
    triangles over and no warning before) none turns over now; turned 30 degrees, some do, and the build says so,
    naming the part and its group."""
    Path("programs/tail.gw.py").write_text(TAIL, encoding="utf-8")
    said = {}
    for bend in (10, 30):
        r = sdk("build", program="programs/tail.gw.py", params={"bend": bend})
        assert "error" not in r, r
        said[bend] = [x for x in r["warnings"] if "triangles over" in x]
    assert said[10] == [], said
    assert len(said[30]) == 1 and said[30][0].startswith("skin: part 0 (tail) turns "), said
    assert "with its smooth weights" in said[30][0], said
