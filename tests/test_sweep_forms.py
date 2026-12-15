"""M2-05: a sweep's width and depth at each point, its rounded ends, and its tight bends as creases."""
from __future__ import annotations

import itertools
import json
import math
import re
from pathlib import Path

import numpy as np
import pytest

from greenware import Asset, bevel, box, cut, geom, intersect, join, loft, sphere, sweep
from greenware.bundle.frame import to_gltf
from greenware.bundle.pose import skinning
from greenware.bundle.skin import clip_keys, make_skin
from greenware.draw.kinds import draw_shape
from greenware.draw.merge import draw_level
from greenware.draw.mesh import place
from greenware.errors import Fault
from greenware.measure.surface import Surface, self_crossings
from greenware.record.limits import LIMITS
from greenware.record.schema import PartsRecord, ShapeRecord
from helpers.three_ways import every_route, sdk
from test_bevel import drawn, fingerprint, manifold, sound
from test_profile_solids import closed, no_slivers, volume

ROUND, RECT = geom.profile_circle(.05, sides=16), (.1, .08)
LINE = [(0, 0, 0), (0, 0, .1), (0, 0, .25), (0, 0, .4)]
SQUARE = [(0, 0, 0), (.5, 0, 0), (.5, .5, 0), (0, .5, 0)]


def bent(deg, radius=.02, leg=.4):
    """A path down to a bend of `deg` degrees at the origin, then forward and down or up."""
    turn = math.radians(deg)
    return geom.rounded_path([(0, 0, leg), (0, 0, 0), (0, -leg * math.sin(turn), -leg * math.cos(turn))], radius)


def corner(deg, leg=.4, plane="yz"):
    """A sharp corner of `deg` degrees at the origin, turning toward -y, or toward -x in the xz plane."""
    turn = math.radians(deg)
    far = (0, -leg * math.sin(turn), -leg * math.cos(turn)) if plane == "yz" else (-leg * math.sin(turn), 0, -leg * math.cos(turn))
    return [(0, 0, leg), (0, 0, 0), far]


def sound_and_whole(m):
    sound(m)
    manifold(m)
    for offset in ((0, 0, 0), (3, -2, 40)):  # as sound() checks the rest
        faces = m.transformed(place(offset)).positions.astype(np.float32).astype(float)[m.indices]
        assert self_crossings(Surface(faces, m.uv0[m.indices])) is None, offset
    return m


# The forearm, the knee and the boot ---------------------------------------------------------------------------------

PROGRAM = '''"""A forearm, a knee bent past 90 degrees and a boot, each a sweep."""
import math

import numpy as np

from greenware import Asset, cut, drop, geom, sweep

PARAMS = {"bend": 110}


def along(path):
    """Each path point's share of the way along it."""
    steps = np.linalg.norm(np.diff(path, axis=0), axis=1)
    return np.r_[0, np.cumsum(steps)] / steps.sum()


def sized(path, shares, widths, depths):
    """A (width, depth) at every path point, from a few."""
    at = along(path)
    return np.column_stack([np.interp(at, shares, widths), np.interp(at, shares, depths)])


def forearm():
    path = np.array([(0, 0, z) for z in np.linspace(0, 0.25, 12)])
    size = sized(path, [0, 0.12, 0.3, 0.6, 0.88, 1], [0.84, 0.96, 1, 0.78, 0.6, 0.64], [0.8, 0.9, 0.92, 0.66, 0.42, 0.42])
    return sweep(geom.profile_circle(0.05, sides=20), path, scale=size, twist=-35, crease_deg=60, round_ends=(0.035, 0.012))


def knee(bend):
    turn = math.radians(bend)
    thigh, shin = np.array([0, 0, 1]), np.array([0, math.sin(turn), -math.cos(turn)])
    path = geom.rounded_path([0.42 * thigh, (0, 0, 0), 0.4 * shin], 0.035, steps=7)
    path = np.vstack([path[:1], [d * thigh for d in (0.34, 0.26, 0.19)], path[1:-1],
                      [d * shin for d in (0.19, 0.24, 0.3, 0.36)], path[-1:]])
    size = sized(path, [0, 0.2, 0.42, 0.5, 0.58, 0.68, 0.9, 1], [1.05, 1.0, 0.78, 0.72, 0.7, 0.72, 0.5, 0.46],
                 [1.12, 1.1, 0.82, 0.74, 0.72, 0.8, 0.5, 0.46])
    return sweep(geom.profile_circle(0.085, sides=24), path, scale=size, crease_deg=45, fold=True, round_ends=(0.04, 0.02))


def boot_outline(width, top, sole, flat):
    """Half an oval over half a rounded box: y is the calf's side of the leg, and the sole's side of the foot."""
    points = []
    for a in np.linspace(0, 2 * math.pi, 28, endpoint=False):
        c, s = math.cos(a), math.sin(a)
        power = 1 - 0.65 * flat if s > 0 else 1
        points.append((math.copysign(abs(c) ** power, c) * width, math.copysign(abs(s) ** power, s) * (sole if s > 0 else top)))
    return points


def boot(thick=0.0):
    ankle, toe = np.array([0, 0, 0.058]), np.array([0, -0.185, 0.044])
    path = geom.rounded_path([(0, 0, 0.3), ankle, toe], 0.03, steps=6)
    path = np.vstack([path[:1], [(0, 0, 0.24), (0, 0, 0.17)], path[1:-1], [(0, -0.1, 0.05), (0, -0.145, 0.047)], path[-1:]])
    at = along(path)
    shares = [0, 0.3, 0.52, 0.64, 0.75, 0.9, 1]

    def row(*values):
        return np.interp(at, shares, values) - thick

    width = row(0.06, 0.058, 0.044, 0.041, 0.046, 0.05, 0.042)
    top = row(0.062, 0.058, 0.05, 0.048, 0.044, 0.03, 0.026)
    sole = row(0.068, 0.066, 0.052, 0.056, 0.05, 0.047, 0.044)
    flat = np.interp(at, shares, [0, 0, 0.4, 1, 1, 1, 1])
    return sweep([boot_outline(*r) for r in zip(width, top, sole, flat)], path, fold=True, crease_deg=40,
                 round_ends=(0.02 if thick else 0, 0.03 if thick else 0.035))


def build(p):
    a = Asset("limbs")
    a.material("skin", base_color=(0.55, 0.34, 0.25), roughness=0.55)
    a.part(forearm(), group="forearm", material="skin", at=(0, 0, 0.1))
    leg = a.part(knee(p.bend), group="knee", material="cloth", at=(0.5, 0, 0.3))
    a.part(cut(boot(), boot(0.006)), group="boot", material="wood", at=(1, 0, 0))
    a.attach("cap", on=leg, at=(0, -0.08, 0))
    a.collision(["forearm"], shape="capsule")
    a.collision(["knee"], shape="hull")
    a.collision(["boot"], shape="box")
    a.levels(count=2, boot=drop(1))
    a.targets(triangles={0: 7000, 1: 3000}, closed=["forearm", "knee"])
    return a
'''
LIMBS: dict = {}
exec(compile(PROGRAM, "limbs.gw.py", "exec"), LIMBS)
LIMB = {"forearm": LIMBS["forearm"](), "knee": LIMBS["knee"](110), "boot": LIMBS["boot"](), "boot's inside": LIMBS["boot"](.006)}


@pytest.mark.parametrize("name", LIMB)
@pytest.mark.parametrize("level", range(4))
def test_a_forearm_a_knee_and_a_boot_are_sound_at_every_level(name, level):
    assert LIMB[name].kind == "sweep"
    sound_and_whole(drawn(LIMB[name], level))


@pytest.mark.parametrize("bend", (60, 90, 130))
def test_the_knee_bends_past_ninety(bend):
    m = sound_and_whole(drawn(LIMBS["knee"](bend)))
    shin = m.positions[np.argmax(m.positions[:, 1])]
    assert (shin[2] > 0) == (bend > 90)  # past 90 degrees the foot is above the knee again


def test_the_limbs_build_alike_on_all_three_routes(workspace):
    (workspace / "programs" / "limbs.gw.py").write_text(PROGRAM, encoding="utf-8")
    built = every_route("build", program="programs/limbs.gw.py")
    assert "error" not in built, built
    assert all(w.startswith("collision: knee's hull is reduced") for w in built["warnings"]), built["warnings"]
    from conftest import validate_glbs

    for report in validate_glbs(sorted((workspace / built["bundle"]).glob("*.glb"))):
        assert report["errors"] == 0 and report["warnings"] == 0, report
    assert sdk("check", bundle=built["bundle"])["ok"]
    side = json.loads((Path(built["bundle"]) / "limbs.gw.json").read_text(encoding="utf-8"))
    assert [(c["group"], c["shape"]) for c in side["gameplay"]["collision"]] == [
        ("forearm", "capsule"), ("knee", "hull"), ("boot", "box")]
    assert len(side["attachments"]) == 1
    text = (Path(built["bundle"]) / "limbs.parts.json").read_text(encoding="utf-8")
    assert '"kind": "mesh"' not in text and '"fold": true' in text


# Width and depth, and an outline at each point -----------------------------------------------------------------------

def ring(m, z):
    return m.positions[np.isclose(m.positions[:, 2], z, atol=1e-9)]


def test_a_width_and_a_depth_size_the_outline_at_each_point():
    m = sound_and_whole(drawn(sweep(RECT, LINE, scale=[1, (2, .5), (1.5, 1), .5])))
    for z, (w, d) in zip((0, .1, .25, .4), ((1, 1), (2, .5), (1.5, 1), (.5, .5))):
        assert np.ptp(ring(m, z), axis=0)[:2] == pytest.approx((.1 * w, .08 * d))
    a, b = (drawn(sweep(ROUND, LINE, scale=s)) for s in ([(.4, .4), .5, (.6, .6), .7], [.4, .5, .6, .7]))
    for one, other in ((a.positions, b.positions), (a.normals, b.normals), (a.uv0, b.uv0), (a.indices, b.indices)):
        np.testing.assert_allclose(one, other, atol=1e-12)


def test_width_and_depth_turn_with_the_twist_and_are_eased_along_it():
    m = sound_and_whole(drawn(sweep(RECT, [(0, 0, 0), (0, 0, .4)], scale=[(1, 1), (2, 1)], twist=90)))
    assert np.ptp(ring(m, .4), axis=0)[:2] == pytest.approx((.08, .2))
    assert len(np.unique(np.round(m.positions[:, 2], 6))) > 6  # cut in steps, each with a size of its own


def test_an_outline_at_each_point_is_the_loft_of_them_on_a_straight_path():
    outlines = [geom.profile_rounded_rect(w, h, .01) for w, h in ((.1, .08), (.2, .05), (.15, .08), (.05, .04))]
    m = sound_and_whole(drawn(sweep(outlines, LINE)))
    for z, o in zip((0, .1, .25, .4), outlines):
        np.testing.assert_allclose(sorted(map(tuple, np.unique(ring(m, z)[:, :2].round(9), axis=0))),
                                   sorted(map(tuple, np.unique(o.round(9), axis=0))), atol=1e-9)
    assert volume(m) == pytest.approx(volume(drawn(loft(outlines, path=LINE))), rel=1e-3)


# Rounded ends --------------------------------------------------------------------------------------------------------

def test_a_rounded_end_reaches_its_length_past_the_path_and_is_half_an_ellipsoid():
    plain, m = drawn(sweep(ROUND, LINE)), sound_and_whole(drawn(sweep(ROUND, LINE, round_ends=(.02, .07))))
    assert m.positions[:, 2].min() == pytest.approx(-.02) and m.positions[:, 2].max() == pytest.approx(.47)
    beyond = m.positions[m.positions[:, 2] > .4]
    out = np.linalg.norm(beyond[:, :2], axis=1) / .05
    np.testing.assert_allclose(out ** 2 + ((beyond[:, 2] - .4) / .07) ** 2, 1, atol=1e-9)
    added = volume(m) - volume(plain)
    assert added == pytest.approx(2 / 3 * volume(plain) / .4 * .09, rel=.03)
    both, one = drawn(sweep(ROUND, LINE, round_ends=.03)), drawn(sweep(ROUND, LINE, round_ends=(0, .03)))
    assert both.positions[:, 2].min() == pytest.approx(-.03) and one.positions[:, 2].min() == 0


def test_a_rounded_end_thins_at_far_levels_and_the_path_and_outline_stay():
    counts = [len(sound_and_whole(drawn(sweep(ROUND, LINE, round_ends=.05), level)).indices) for level in range(4)]
    assert counts == sorted(counts, reverse=True) and counts[0] > counts[-1]
    for level in range(4):  # the triangles promised before drawing cover them all
        from greenware.draw.curved import triangles

        assert counts[level] <= triangles("sweep", sweep(ROUND, LINE, round_ends=.05).params)
    for shape in (sweep(ROUND, LINE, scale=[1, (2, 1), 1, 1]), sweep(ROUND, bent(100), fold=True)):
        np.testing.assert_array_equal(drawn(shape).indices, drawn(shape, 3).indices)


@pytest.mark.parametrize("outline", [ROUND, RECT, [(0, 0), (.1, 0), (.1, .03), (.03, .03), (.03, .1), (0, .1)]])
@pytest.mark.parametrize("crease", (None, 60))
def test_texture_runs_on_over_a_rounded_end_without_a_smear(outline, crease):
    m = sound_and_whole(drawn(sweep(outline, LINE, round_ends=.04, crease_deg=crease)))
    assert m.uv0[:, 1].min() == 0 and m.uv0[:, 1].max() == pytest.approx(1)
    faces, uv = m.positions[m.indices], m.uv0[m.indices]
    u, v = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    assert np.all(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0] > 1e-7)  # every triangle has its own piece, and none is mirrored
    # how fast V climbs along each triangle, per metre
    p, q = faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0]
    n = np.cross(p, q)
    rate = np.linalg.norm(np.cross(n, u[:, 1:] * q - v[:, 1:] * p), axis=1) / (n ** 2).sum(axis=1)
    assert rate.max() < 2 * rate.min() or len(outline) == 6  # but for the L, which is near its middle at one corner


def test_normals_run_smoothly_from_a_side_onto_a_rounded_end():
    m = drawn(sweep(ROUND, LINE, round_ends=.05, crease_deg=45))
    rim = np.isclose(m.positions[:, 2], .4)
    for place in np.unique(m.positions[rim], axis=0):
        at = m.normals[np.all(m.positions == place, axis=1)]
        assert np.allclose(at, at[0])
    assert m.normals[np.argmax(m.positions[:, 2])] == pytest.approx((0, 0, 1), abs=1e-3)


# Creases -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("deg", (45, 60, 90, 130, 150))
def test_the_crease_lies_where_the_two_sides_meet_and_each_side_keeps_its_shape(deg):
    """On an even tube the crease is in the plane halfway between the two runs, and every other corner is still as far
    from its run's middle line as the outline is."""
    m = sound_and_whole(drawn(sweep(ROUND, bent(deg), fold=True)))
    turn = math.radians(deg)
    down, on = np.array([0, 0, -1.0]), np.array([0, -math.sin(turn), -math.cos(turn)])
    half, inward = down + on, on - down
    half, inward = half / np.linalg.norm(half), inward / np.linalg.norm(inward)
    inside = m.positions[m.positions @ inward > 1e-6]
    off = inside @ half
    assert (np.abs(off) < 1e-9).sum() >= 10  # the crease itself
    deepest = inside[np.abs(off) < 1e-9] @ inward
    assert deepest.max() == pytest.approx(.05 / math.cos(turn / 2), rel=1e-6)
    for way, beside in ((down, off < -1e-9), (on, off > 1e-9)):
        # inside corners past the round of the bend: on the tube round that run
        points = inside[beside]
        points = points[np.abs(points @ way) > .02 * math.tan(turn / 2) + 1e-9]
        from_run = np.linalg.norm(points - np.outer(points @ way, way), axis=1)
        assert from_run.max() <= .05 + 1e-9 and from_run.min() >= .05 * math.cos(math.pi / 16) - 1e-9


def test_a_path_turned_round_creases_alike():
    path = bent(100)
    a, b = (sound_and_whole(drawn(sweep(ROUND, p, fold=True))) for p in (path, path[::-1]))
    assert volume(a) == pytest.approx(volume(b), rel=1e-9) and len(a.indices) == len(b.indices)
    np.testing.assert_allclose(sorted(map(tuple, np.unique(a.positions.round(7), axis=0))),
                               sorted(map(tuple, np.unique(b.positions.round(7), axis=0))), atol=2e-7)


def test_fold_changes_nothing_where_nothing_folds():
    for shape in (dict(outline=ROUND, path=bent(60, .08)), dict(outline=RECT, path=LINE, twist=40, crease_deg=30)):
        a, b = drawn(sweep(**shape)), drawn(sweep(**shape, fold=True))
        for one, other in ((a.positions, b.positions), (a.normals, b.normals), (a.uv0, b.uv0), (a.indices, b.indices)):
            assert one.tobytes() == other.tobytes()


def test_fold_on_a_sweep_that_never_creases_draws_it_as_without_fold_at_every_level():
    forearm = dict(outline=geom.profile_circle(.05, sides=20), path=[(0, 0, z) for z in np.linspace(0, .25, 12)],
                   twist=720)
    for level in range(6):
        a, b = drawn(sweep(**forearm), level), drawn(sweep(**forearm, fold=True), level)
        for one, other in ((a.positions, b.positions), (a.normals, b.normals), (a.uv0, b.uv0), (a.indices, b.indices)):
            assert one.tobytes() == other.tobytes()


KNEE = """from greenware import Asset, box, drop, geom, sweep


def build(p):
    a = Asset("knee")
    path = geom.rounded_path([(0, 0, 0.4), (0, 0, 0), (0, -0.38, -0.13)], 0.02)
    a.part(sweep(geom.profile_circle(0.05, sides=20), path, twist=180, fold=True), group="leg", material="skin")
    a.part(box(0.02, 0.02, 0.02), group="tag", material="skin", at=(0.3, 0, 0))
    a.levels(count=2, tag=drop(1))
    a.targets(triangles={1: 500})
    return a
"""


def test_a_far_level_target_a_twisted_crease_misses_names_the_crease(workspace):
    (workspace / "programs" / "knee.gw.py").write_text(KNEE, encoding="utf-8")
    error = sdk("build", program="programs/knee.gw.py")["error"]
    assert error["code"] == "TARGET_FAILED", error
    assert "part 0 (leg) creases, so a twisted sweep keeps its full-detail twist steps at every level" in error["message"]


def test_a_crease_is_sharp_under_crease_deg_and_smooth_over_it():
    def normals(crease):
        m = drawn(sweep(ROUND, bent(90), fold=True, crease_deg=crease))
        deepest = m.positions[np.argmax(m.positions @ [0, -1, 1])]
        return np.unique(m.normals[np.all(m.positions == deepest, axis=1)].round(6), axis=0)

    assert len(normals(None)) >= 2 and len(normals(45)) == 2 and len(normals(120)) == 1


def test_texture_meets_at_a_crease_at_the_rate_it_runs_everywhere():
    """What the fold hides is left out, not squeezed into the crease."""
    path = bent(90)
    m = drawn(sweep(ROUND, path, fold=True))
    whole = np.linalg.norm(np.diff(path, axis=0), axis=1).sum()
    outward = m.normals @ [0, 1, -1]
    for way, other in ((0, -1, 0), (0, 0, 1)), ((0, 0, 1), (0, -1, 0)):  # the inside of each run, beside the crease
        at, v = m.positions @ way, np.minimum(m.uv0[:, 1], 1 - m.uv0[:, 1]) * whole
        inside = (outward < -.9) & (at - m.positions @ other > .003) & (np.abs(m.normals @ way) < .5)  # not the cap
        assert (at[inside] < .06).sum() >= 4
        np.testing.assert_allclose(v[inside], .4 - at[inside], atol=.003)  # to within the bend's first mitre


@pytest.mark.parametrize("twist", (0, 90, 180))
@pytest.mark.parametrize("start", (0, 4, 12))
def test_a_closed_ring_creases_at_every_corner_wherever_it_starts(twist, start):
    path = np.roll(geom.rounded_path(SQUARE, .01, steps=5, closed=True), -start, axis=0)
    m = sound_and_whole(drawn(sweep((.08, .08), path, closed=True, fold=True, twist=twist)))
    assert volume(m) == pytest.approx(.0064 * 2 * .99, rel=.03)
    sound_and_whole(drawn(sweep(ROUND, path, closed=True, fold=True, crease_deg=45)))
    sound_and_whole(drawn(sweep((.08, .08), path, closed=True, fold=True, scale=[(1, .5)] * len(path))))


def test_a_closed_rings_width_and_depth_must_meet_at_the_seam():
    path = geom.rounded_path(SQUARE, .1, closed=True)
    with pytest.raises(Fault, match="ends cannot meet") as refused:
        drawn(sweep((.08, .08), path, closed=True, twist=90, scale=[(1, .5)] * len(path)))
    assert "multiple of 180" in refused.value.next
    sound_and_whole(drawn(sweep((.08, .08), path, closed=True, twist=180, scale=[(1, .5)] * len(path))))


def test_two_bends_too_close_for_their_own_creases_share_one():
    staple = geom.rounded_path([(0, -.5, 0), (0, 0, 0), (0, .05, -.05), (0, .05, -.6)], .01)
    sound_and_whole(drawn(sweep(ROUND, staple, fold=True)))



TWISTED = {"flat bar, 150 degrees": sweep((.1, .04), corner(150), twist=90, fold=True),
           "flat bar, 165 degrees": sweep((.1, .04), corner(165), twist=90, fold=True),
           "round, twist 180": sweep(ROUND, bent(110), twist=180, fold=True),
           "pairs, twist 200": sweep(ROUND, bent(110), twist=200, fold=True, scale=[(1.2, .8)] * len(bent(110)))}


@pytest.mark.parametrize("name", TWISTED)
def test_a_twisted_crease_is_the_same_at_every_level(name):
    first = sound_and_whole(drawn(TWISTED[name]))
    for level in range(1, 6):
        m = drawn(TWISTED[name], level)
        np.testing.assert_array_equal(m.positions, first.positions)
        np.testing.assert_array_equal(m.indices, first.indices)


@pytest.mark.parametrize("outline,path,twist", [((.1, .04), corner(165), 90), (ROUND, bent(110), 180)])
def test_the_step_a_refusal_names_draws_at_every_level(outline, path, twist):
    with pytest.raises(Fault, match="folds onto itself") as refused:  # a build draws full detail first
        drawn(sweep(outline, path, twist=twist))
    assert refused.value.next.startswith("write fold=True")
    for level in range(6):
        sound_and_whole(drawn(sweep(outline, path, twist=twist, fold=True), level))


ARM = """from greenware import Asset, box, drop, sweep


def build(p):
    a = Asset("arm")
    path = [(0, 0, 0.4), (0, 0, 0), (0, -0.2, 0.34641)]
    a.part(sweep((0.1, 0.04), path, twist=90, fold=True), group="arm", material="skin")
    a.part(box(0.02, 0.02, 0.02), group="tag", material="skin", at=(0.3, 0, 0))
    a.levels(count=4, tag=drop(1))
    return a
"""


def test_every_far_level_of_a_twisted_crease_ships_sound(workspace):
    from greenware.bundle.read import read_level
    from greenware.draw.kinds import _against_normals

    (workspace / "programs" / "arm.gw.py").write_text(ARM, encoding="utf-8")
    built = sdk("build", program="programs/arm.gw.py")
    assert "error" not in built, built
    glbs = sorted((workspace / built["bundle"]).glob("*.glb"))
    assert len(glbs) == 2  # the arm is the same at every level, so the levels stop once the tag is gone
    for glb in glbs:
        for prim in read_level(glb)[1]:
            positions, normals = (np.asarray(a, np.float64) for a in (prim.positions, prim.normals))
            assert not len(_against_normals(positions, normals, prim.indices)), glb.name
            assert self_crossings(Surface(positions[prim.indices], prim.uv0[prim.indices])) is None, glb.name


STAR = [((.06, .025)[i % 2] * math.cos(math.pi * i / 5 + math.pi / 2), (.06, .025)[i % 2] * math.sin(math.pi * i / 5 + math.pi / 2))
        for i in range(10)]
CIRCLE = geom.profile_circle(.05, sides=10)


@pytest.mark.parametrize("fold", (False, True))
@pytest.mark.parametrize("plane", ("xz", "yz"))
@pytest.mark.parametrize("sizes", [{"outline": ROUND, "scale": [(.5, 1.4), (1, .9), (1.5, .4)]},
                                   {"outline": [CIRCLE, STAR, CIRCLE]}], ids=("pairs", "outlines"))
def test_a_section_that_changes_at_a_sharp_corner_is_refused_or_sound(sizes, plane, fold):
    try:
        m = drawn(sweep(path=corner(165, plane=plane), fold=fold, **sizes))
    except Fault as refused:
        assert re.search("passes through itself|folds onto itself|cannot crease", str(refused)), refused
        return
    sound_and_whole(m)


def test_a_sound_crease_far_from_the_origin_is_drawn():
    for shape in (sweep((.1, .08), np.asarray(bent(110)) + (3, -2, 40), fold=True, twist=90),
                  sweep((.1, .08), np.asarray(geom.rounded_path(SQUARE, .01, steps=8, closed=True)) + (3, -2, 40),
                        closed=True, fold=True, twist=180)):
        sound_and_whole(drawn(shape))


@pytest.mark.parametrize("word", ("knee", "elbow", "leg", "arm", "boot", "figure", "limb", "rounded end", "crease"))
def test_a_figures_words_find_the_sweep(word):
    from greenware import discover

    assert "kind:sweep" in [m["id"] for m in discover(query=word, limit=4).matches]


# Every mix -----------------------------------------------------------------------------------------------------------

SIZES = {"plain": {}, "number": {"scale": lambda n: np.linspace(1, .7, n)},
         "pair": {"scale": lambda n: np.column_stack([np.linspace(1, .7, n), np.linspace(.8, 1.1, n)])},
         "outlines": {"outline": lambda n: [geom.profile_rounded_rect(.1, .06 + .04 * i / n, .02) for i in range(n)]}}
MIXES = list(itertools.product(SIZES, (0, .03, (0, .05)), ("eased", "folds"), (None, 45), (0, 20)))


@pytest.mark.parametrize("size,ends,bend,crease,twist", MIXES)
def test_every_mix_is_sound_near_and_far(size, ends, bend, crease, twist):
    path = bent(110) if bend == "folds" else bent(60, .1)
    options = {key: make(len(path)) for key, make in SIZES[size].items()}
    shape = sweep(options.pop("outline", ROUND), path, round_ends=ends, crease_deg=crease, twist=twist,
                  fold=bend == "folds", **options)
    for level in (0, 1, 3) if twist or ends else (0,):
        sound_and_whole(drawn(shape, level))


FORMS = {"pairs": sweep(RECT, LINE, scale=[(1, 1), (1.5, .6), (1, 1), (.5, .5)]),
         "outlines": sweep([geom.profile_rect(w, .08) for w in (.1, .2, .1, .1)], LINE),
         "one rounded end": sweep(RECT, LINE, round_ends=(0, .05)), "two": sweep(RECT, LINE, round_ends=.05),
         "crease": sweep(RECT, bent(100), fold=True), "smooth crease": sweep(ROUND, bent(100), fold=True, crease_deg=45),
         "crease and end": sweep(RECT, bent(100), fold=True, round_ends=(0, .04))}


@pytest.mark.parametrize("name", FORMS)
@pytest.mark.parametrize("edges", ("top", "bottom", "sides", "all"))
def test_a_bevel_on_each_form(name, edges):
    none = {"top": ("one rounded end", "two", "crease and end"), "bottom": ("two",), "sides": ("smooth crease",)}
    if name in none.get(edges, ()):
        with pytest.raises(Fault, match="found none"):
            drawn(bevel(FORMS[name], .004, edges=edges))
        return
    sound(drawn(bevel(FORMS[name], .004, edges=edges)))


@pytest.mark.parametrize("name", [*FORMS, *LIMB])
@pytest.mark.parametrize("make", (cut, join, intersect))
def test_each_form_is_a_booleans_operand(name, make):
    form, block = {**FORMS, **LIMB}[name], box(.3, .07, .2, at=(0, .01, .12))
    for shape in (make(form, block), make(block, form)):
        m = drawn(shape)
        assert closed(m) and no_slivers(m) and volume(m) > 0


# Skinned -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rest", (60, 110, 130))
def test_a_creased_limb_neither_tears_nor_folds_as_its_joint_moves(rest):
    turn = math.radians(rest)
    a = Asset("leg")
    thigh = a.bone("thigh", at=(0, 0, 1), toward=(0, 0, -1), length=.4)
    way = np.array([0, -math.sin(turn), math.cos(turn)])
    shin = a.bone("shin", on=thigh, toward=way, length=.4)
    knee = np.array([0, 0, .4])
    path = geom.rounded_path([(0, 0, .03), knee, knee + .37 * way], .02)
    path = np.vstack([path[:1], [(0, 0, z) for z in (.12, .2, .26)], path[1:-1], [knee + d * way for d in (.14, .2, .28)],
                      path[-1:]])
    a.part(sweep(ROUND, path, crease_deg=45, fold=True, round_ends=.02), group="leg", material="skin", on=thigh)
    a.part(sphere(.049), group="cap", material="bone", on=shin)
    record = PartsRecord.model_validate(a.to_record(source="0" * 64, params={}))
    leg = next(p.mesh for p in draw_level(record).primitives if p.material == "skin")
    skin, tri = make_skin(record), leg.indices.astype(int)
    rest_at, normals = (np.asarray(to_gltf(v), np.float32).astype(float) for v in (leg.positions, leg.normals))
    _, first, weld = np.unique(leg.positions.astype(np.float32), axis=0, return_index=True, return_inverse=True)
    moved = 0.0
    for t in clip_keys(2)[1]:
        take = np.einsum("vk,vkij->vij", leg.weights.astype(float), skinning(skin, t)[leg.joints.astype(int)])
        at = np.einsum("vij,vj->vi", take[:, :3, :3], rest_at) + take[:, :3, 3]
        lean = np.einsum("vij,vj->vi", take[:, :3, :3], normals)
        np.testing.assert_allclose(at, at[first][weld.ravel()], atol=1e-9)  # corners that were one still are
        face = np.cross(at[tri[:, 1]] - at[tri[:, 0]], at[tri[:, 2]] - at[tri[:, 0]])
        assert np.all(np.einsum("ij,ij->i", face, lean[tri].sum(axis=1)) > 0)
        moved = max(moved, float(np.linalg.norm(at - rest_at, axis=1).max()))
    assert moved > .15  # the shin's end did follow its bone


LEG = """import math

import numpy as np

from greenware import Asset, geom, sphere, sweep

PARAMS = {"rest": 110, "cap": 0.049, "foot": "none"}


def build(p):
    a = Asset("leg")
    turn = math.radians(p.rest)
    thigh = a.bone("thigh", at=(0, 0, 1), toward=(0, 0, -1), length=0.4)
    way = np.array([0, -math.sin(turn), math.cos(turn)])
    shin = a.bone("shin", on=thigh, toward=way, length=0.37)
    knee = np.array([0, 0, 0.4])
    points = [(0, 0, 0.03), knee, knee + 0.37 * way]
    toe = np.array([0, 0.34, -0.94]) / np.linalg.norm([0, 0.34, -0.94])
    if p.foot != "none":
        foot = a.bone("foot", on=shin, toward=toe, length=0.15)
    if p.foot == "through":  # the sweep runs on through the ankle
        points.append(knee + 0.37 * way + 0.15 * toe)
    if p.foot == "split":  # a sweep for each bone
        points = points[:2]
        a.part(sweep(geom.profile_circle(0.05, sides=16), [(0, 0, 0), (0, 0, 0.37)], round_ends=0.02), group="leg",
               material="skin", on=shin)
    a.part(sweep(geom.profile_circle(0.05, sides=16), geom.rounded_path(points, 0.02) if len(points) > 2 else points,
                 crease_deg=45, fold=True, round_ends=0.02), group="leg", material="skin", on=thigh)
    if p.foot in ("own", "split"):  # the foot a sweep of its own
        a.part(sweep(geom.profile_circle(0.045, sides=16), [(0, 0, 0), (0, 0, 0.15)], round_ends=0.02), group="foot",
               material="skin", on=foot)
    if p.cap:
        a.part(sphere(p.cap), group="cap", material="bone", on=shin)
    return a
"""
FOLDS = r"skin: part 0 \({}\) turns \d+ triangles over near \(\S+, \S+, \S+\) as bones? {} turns? in the test clip: "
ONE = FOLDS.format("leg", "shin") + "the sweep runs on past the joint where shin starts; give shin a part as thick as the sweep there"
MORE = ("the sweep runs on past the joints where {} start, and a sweep bends well at one joint; end it at each of those "
        "joints and start another sweep on the next bone")


def skin_warnings(workspace, **params):
    (workspace / "programs" / "leg.gw.py").write_text(LEG, encoding="utf-8")
    built = sdk("build", program="programs/leg.gw.py", params=params)
    assert "error" not in built, built
    return [w for w in built["warnings"] if w.startswith("skin:")]


@pytest.mark.parametrize("rest", (60, 110, 130, 150))
@pytest.mark.parametrize("cap", (0, .02, .049))
def test_a_skinned_sweep_over_a_joint_warns_until_the_lower_bone_has_a_part_as_thick(workspace, rest, cap):
    said = skin_warnings(workspace, rest=rest, cap=cap)
    if cap == .049:  # the step the warning gives, followed
        assert said == []
    else:
        assert len(said) == 1 and re.fullmatch(ONE, said[0]), said


@pytest.mark.parametrize("cap", (0, .049))
def test_a_sweep_run_on_through_a_second_joint_is_told_to_end_at_each(workspace, cap):
    said = skin_warnings(workspace, cap=cap, foot="through")
    assert len(said) == 1 and re.fullmatch(FOLDS.format("leg", "shin") + MORE.format("shin, foot"), said[0]), said
    assert skin_warnings(workspace, cap=cap, foot="split") == []  # the step, followed


TAIL = """import numpy as np

from greenware import Asset, geom, sphere, sweep

PARAMS = {"starts": [0], "cap": 0.0}


def build(p):
    a = Asset("tail")
    frames, bones = [], []
    for i, toward in enumerate([(0, -1, 0)] + [(0, 0.17, 0.98)] * 4):  # five bones, each turned 10 degrees
        frames.append(geom.bone_world_frame(frames[-1] if i else None, at=None if i else (0, 0, 0.5), toward=toward,
                                            parent_length=0.15 if i else 0.0))
        bones.append(a.bone(f"b{i}", on=bones[-1] if i else None, at=None if i else (0, 0, 0.5), toward=toward,
                            length=0.15))
    heads = [f[:3, 3] for f in frames] + [frames[-1][:3, :3] @ (0, 0, 0.15) + frames[-1][:3, 3]]
    starts = [*p.starts, 5]
    for s, e in zip(starts[:-1], starts[1:]):  # a sweep from bone s's head to bone e's, on bone s
        inside = np.linalg.inv(frames[s])
        path = (inside[:3, :3] @ np.array(heads[s:e + 1]).T).T + inside[:3, 3]
        path = geom.rounded_path(path, 0.02) if len(path) > 2 else path
        a.part(sweep(geom.profile_circle(0.04, sides=16), path, crease_deg=45, fold=True, round_ends=0.02),
               group=f"tail{s}", material="skin", on=bones[s])
    if p.cap:
        a.part(sphere(p.cap), group="cap", material="skin", on=bones[1])
    return a
"""


@pytest.mark.parametrize("cap", (0, .04))
def test_a_sweep_along_a_tail_of_five_bones_is_told_to_end_at_each_joint(workspace, cap):
    (workspace / "programs" / "tail.gw.py").write_text(TAIL, encoding="utf-8")

    def said(**params):
        built = sdk("build", program="programs/tail.gw.py", params=params)
        assert "error" not in built, built
        return [w for w in built["warnings"] if w.startswith("skin:")]

    one = said(cap=cap)
    assert len(one) == 1 and re.fullmatch(FOLDS.format("tail0", "b1") + MORE.format("b1, b2, b3, b4"), one[0]), one
    assert said(cap=cap, starts=[0, 1, 2, 3, 4]) == []  # the step, followed


FIGURE = """from greenware import Asset, box, geom, sweep

PARAMS = {"ends": 0.05}


def limb(length, r0, r1, ends):
    return sweep(geom.profile_circle(1.0, sides=12), [(0, 0, 0), (0, 0, length / 2), (0, 0, length)],
                 scale=[(r0, r0 * 0.9), ((r0 + r1) / 2, (r0 + r1) / 2 * 0.9), (r1, r1 * 0.9)], round_ends=ends)


def build(p):
    a = Asset("figure")
    hips = a.bone("hips", at=(0, 0, 0.5), role="hips")
    spine = a.bone("spine", on=hips, length=0.3, role="spine")
    thigh = a.bone("thigh_l", on=hips, at=(0.06, 0, -0.03), toward=(0.12, -0.08, -1), length=0.24, role="left_upper_leg")
    shin = a.bone("shin_l", on=thigh, length=0.22, role="left_lower_leg")
    foot = a.bone("foot_l", on=shin, toward=(0, 1, 0.35), length=0.08, role="left_foot")
    a.part(box(0.2, 0.12, 0.1), group="pelvis", material="cloth", on=hips)
    a.part(limb(0.3, 0.09, 0.08, p.ends), group="torso", material="cloth", on=spine)
    a.part(limb(0.24, 0.05, 0.04, p.ends), group="leg", material="cloth", on=thigh)
    a.part(limb(0.22, 0.04, 0.03, p.ends), group="leg", material="cloth", on=shin)
    a.part(box(0.05, 0.04, 0.1, at=(0, 0, 0.04)), group="foot", material="skin", on=foot)
    return a
"""


@pytest.mark.parametrize("ends", (.02, .05))
def test_a_long_rounded_end_past_an_ankle_is_not_blamed_for_folds_by_the_knee(workspace, ends):
    (workspace / "programs" / "figure.gw.py").write_text(FIGURE, encoding="utf-8")
    built = sdk("build", program="programs/figure.gw.py", params={"ends": ends})
    assert "error" not in built and not [w for w in built["warnings"] if w.startswith("skin:")], built


ANKLE = """from greenware import Asset, box, geom, sweep


def build(p):
    a = Asset("ankle")
    shin = a.bone("shin", at=(0, 0, 0.5), toward=(0, 0, -1), length=0.42)
    foot = a.bone("foot", on=shin, toward=(0, -1, 0), length=0.15)
    a.part(sweep(geom.profile_circle(0.035, sides=16), [(0, 0, 0), (0, 0, 0.42)], scale=[1.15, 0.86],
                 round_ends=(0.02, 0.05), crease_deg=45), group="leg", material="skin", on=shin)
    a.part(box(0.06, 0.04, 0.16, at=(0, 0, 0.07)), group="foot", material="skin", on=foot)
    return a
"""


def test_a_rounded_end_past_an_ankle_that_does_not_fold_gives_no_warning(workspace):
    (workspace / "programs" / "ankle.gw.py").write_text(ANKLE, encoding="utf-8")
    built = sdk("build", program="programs/ankle.gw.py")
    assert "error" not in built and not [w for w in built["warnings"] if w.startswith("skin:")], built


# Refusals ------------------------------------------------------------------------------------------------------------

REFUSED = """from greenware import Asset, geom, sweep


def build(p):
    a = Asset("arm")
    path = geom.rounded_path([(0, 0, 0.4), (0, 0, 0), (0, 0.4, 0.1)], 0.02)
    a.part(sweep(geom.profile_circle(0.05, sides=16), path, crease_deg=45), group="arm", material="skin")
    return a
"""


def test_a_tight_bend_is_refused_naming_the_option_and_the_place_and_the_step_builds(workspace):
    program = workspace / "programs" / "arm.gw.py"
    program.write_text(REFUSED, encoding="utf-8")
    error = every_route("build", program="programs/arm.gw.py")["error"]
    assert error["code"] == "BAD_GEOMETRY" and "fold=True" in error["message"], error
    x, y, z = map(float, re.search(r"near \(([^,]+), ([^,]+), ([^)]+)\), by path point \d+", error["message"]).groups())
    assert math.dist((x, y, z), (0, 0, 0)) < .03  # the bend
    option = re.search(r"write (\S+) in this sweep", error["next"])[1]
    program.write_text(REFUSED.replace("crease_deg=45", f"crease_deg=45, {option}"), encoding="utf-8")
    assert "error" not in sdk("build", program="programs/arm.gw.py")


@pytest.mark.parametrize("path", [
    bent(140, .01, leg=.1),  # the crease would run off the ends
    [(0, 0, 0), (1, 0, 0), (0, .01, 0)]])  # a hairpin
def test_a_bend_that_cannot_crease_says_what_to_do_and_does_not_name_the_option(path):
    with pytest.raises(Fault) as plain:
        drawn(sweep(ROUND, path))
    assert "fold=True" not in str(plain.value) + plain.value.next and "make the outline narrower" in plain.value.next
    with pytest.raises(Fault, match="cannot crease"):
        drawn(sweep(ROUND, path, fold=True))


def test_a_crease_with_no_room_is_drawn_once_the_path_beside_it_is_longer():
    with pytest.raises(Fault, match="cannot crease") as refused:
        drawn(sweep(ROUND, bent(140, .01, leg=.1), fold=True))
    assert "lengthen the path on both sides of the bend" in refused.value.next
    sound_and_whole(drawn(sweep(ROUND, bent(140, .01, leg=.25), fold=True)))


def test_a_path_that_passes_through_itself_is_refused_once_it_folds():
    loop = geom.rounded_path([(0, 0, 0), (.5, 0, 0), (.5, .5, 0), (.2, .5, 0), (.2, -.5, 0)], .02)
    with pytest.raises(Fault, match="pass through each other"):
        drawn(sweep(ROUND, loop, fold=True))


SIX = [geom.profile_circle(.05, sides=6)] * 4


@pytest.mark.parametrize("make,says", [
    (lambda: sweep(RECT, LINE, scale=[1, (1, 2), 1]), "one number greater than 0, or one \\(width, depth\\) pair"),
    (lambda: sweep(RECT, LINE, scale=[1, (1, 2, 3), 1, 1]), "pair"),
    (lambda: sweep(RECT, LINE, scale=[1, (1, 0), 1, 1]), "greater than 0"),
    (lambda: sweep(SIX, LINE, scale=2), "not both"),
    (lambda: sweep(SIX[:3], LINE), "one for each of the 4 path points"),
    (lambda: sweep([*SIX[:3], geom.profile_circle(.05, sides=7)], LINE), "same number of corners"),
    (lambda: sweep(RECT, LINE, round_ends=-1), "round_ends must be metres"),
    (lambda: sweep(RECT, LINE, round_ends=(1, 2, 3)), "round_ends must be metres"),
    (lambda: sweep(RECT, LINE, round_ends="wide"), "round_ends must be metres"),
    (lambda: sweep(RECT, LINE, round_ends=float("nan")), "round_ends must be metres"),
    (lambda: sweep(RECT, LINE, round_ends=LIMITS["round_end_least_m"] / 2), "round_ends must be metres"),
    (lambda: sweep(RECT, SQUARE, closed=True, round_ends=.1), "no ends to round"),
    (lambda: sweep(RECT, LINE, fold=1), "fold must be True or False"),
    (lambda: sweep(geom.profile_circle(.1, sides=500), [(0, 0, z) for z in np.linspace(0, 1, 400)], round_ends=50.0),
     "one part may have")])
def test_a_bad_call_is_refused_by_the_author(make, says):
    with pytest.raises(ValueError, match=says):
        make()


@pytest.mark.parametrize("change", [
    {"scale": [1, [1, 2], 1, 1]}, {"scale": [[1, 2]] * 3}, {"scale": [[1, 0]] * 4}, {"round_ends": .1},
    {"round_ends": [0, -1]}, {"round_ends": [0, .1], "closed": True}, {"fold": 1}, {"outlines": [[.1, .1]] * 4},
    {"outline": None, "outlines": [[.1, .1]] * 3}, {"outline": None, "outlines": [[.1, .1]] * 4, "scale": 2.0},
    {"outline": None, "outlines": [*[[.1, .1]] * 3, [[0, 0], [1, 0], [0, 1]]]}])
def test_the_record_refuses_what_the_author_would(change):
    params = {"outline": [.1, .08], "path": [list(map(float, p)) for p in LINE], **change}
    params = {k: v for k, v in params.items() if v is not None}
    with pytest.raises(ValueError):
        ShapeRecord.model_validate({"kind": "sweep", "params": params})


def test_a_record_holds_nothing_new_for_a_sweep_that_asks_for_nothing_new():
    assert set(sweep(RECT, LINE, scale=[1, 2, 1, 1], round_ends=0, fold=False).params) == {"outline", "path", "scale"}


# The same bytes everywhere -------------------------------------------------------------------------------------------

PINNED = {
    "pairs": "bfd62ea8cccafd7f", "outlines": "119285f1931f5de6", "two": "e97e0a7b90418e58", "crease": "301c8d977032ebc9", "smooth crease": "489cd4ebc1e3dec0", "crease and end": "fd6b8869a86ebc02", "forearm": "ae27eda7f2dfa237",
    "knee": "952e140878eb528f", "boot": "6aa6524159c2793f"}


@pytest.mark.parametrize("name", PINNED)
def test_the_bytes_are_the_same_on_every_machine(name):
    assert fingerprint({**FORMS, **LIMB}[name], False) == PINNED[name]


# As main drew them before M2-05, at 832c2b6: to the micrometre, as each machine's sines and cosines differ.
BEFORE = {
    "round the bend": (sweep(ROUND, bent(90, .1), crease_deg=45), "7bbdf7c4dbb141da"),
    "tapered and twisted": (sweep(RECT, LINE, scale=[1, .8, .6, .9], twist=75), "64dce3e189cfbdfe"),
    "a turn at each point": (sweep([(0, 0), (.1, 0), (0, .1)], LINE, twist=[0, 10, 40, 5], crease_deg=20), "3a3b94e9800563c7"),
    "a closed ring": (sweep((.04, .04), geom.arc(.3, 0, 330, samples=24), closed=True, twist=90, crease_deg=0), "f270f78df6d01690"),
    "a mitred corner": (sweep(RECT, [(0, 0, 0), (.4, 0, 0), (.4, .4, .1)], scale=.5), "bf17c176bb6fdb41")}


@pytest.mark.parametrize("name", BEFORE)
def test_a_sweep_of_before_is_drawn_as_it_was(name):
    shape, expected = BEFORE[name]
    assert fingerprint(shape, False) == expected
