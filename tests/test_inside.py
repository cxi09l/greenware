"""M2-07: asset.inside(inner, outer) warns of each place where the inner part shows through the outer one.

Most cases are drawn in memory and checked there: the check is geometry, so nothing here needs an engine. The cases
through `build` and `measure` are at the end."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
import pytest

from greenware import Asset, box, capsule, cut, cylinder, drop, loft, mesh, revolve, show_from, sphere, sweep, tube
from greenware.bundle.read import Bundle, decode_level
from greenware.bundle.write import make_bundle
from greenware.draw.merge import draw_level
from greenware.measure import inside
from greenware.measure.report import showing_message
from greenware.record.binary import BinaryReader
from greenware.record.limits import LIMITS
from greenware.record.schema import PartsRecord
from helpers.three_ways import every_route, sdk


def drawn(asset):
    blob = asset.binary_bytes()
    record = PartsRecord.model_validate(asset.to_record(source="0" * 64, params={}))
    binary = BinaryReader(blob) if blob else None
    made = make_bundle(record, [draw_level(record, 0, binary=binary)], "x", binary=binary, binary_bytes=blob or None)
    levels = [decode_level(made["files"][lv["file"]]) for lv in made["sidecar"]["levels"]]
    return Bundle(Path("."), made["sidecar"], levels, "g", skin=made["glb_skin"]), record


def rows(asset):
    return inside.checked(*drawn(asset))[0]


def notes(asset):
    return inside.checked(*drawn(asset))[1]


def pair(inner, outer, at=(0, 0, 0), turn=None, fit="worn", **options):
    a = Asset("pair")
    a.part(outer, group="jacket", material="cloth")
    a.part(inner, group="body", material="skin", at=at, turn=turn)
    a.inside("body", "jacket", fit=fit, **options)
    return a


def limb(radius, length, *, n=32, m=40, bumps=(), open_=True, flip=False):
    """A round limb up +Z from its foot. Each bump is (degrees round, height, how far out, how wide)."""
    angle, up = np.meshgrid(np.linspace(0, 2 * np.pi, n, endpoint=False), np.linspace(0, length, m))
    r = np.full(angle.shape, float(radius))
    for degrees, z, out, wide in bumps:
        turn = np.angle(np.exp(1j * (angle - math.radians(degrees)))) * radius
        r += out * np.exp(-(turn ** 2 + (up - z) ** 2) / wide ** 2)
    points = np.stack([r * np.cos(angle), r * np.sin(angle), up], axis=2).reshape(-1, 3)
    faces = [t for j in range(m - 1) for i in range(n)
             for a, b, c, d in [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i)]
             for t in [(a, b, c), (a, c, d)]]
    if not open_:
        points = np.concatenate([points, [[0, 0, 0], [0, 0, length]]])
        for i in range(n):
            j = (i + 1) % n
            faces += [(m * n, j, i), (m * n + 1, (m - 1) * n + i, (m - 1) * n + j)]
    faces = np.array(faces)
    return points, faces[:, ::-1] if flip else faces


def near(row, place):
    return float(np.linalg.norm(np.subtract(row["near_m"], place)))


JACKETS = {  # 0.5 m long over the hips, from 0.8 m up
    "open mesh": lambda: mesh(*limb(0.18, 0.5, n=48)),
    "open mesh, seen from both sides": lambda: mesh(*limb(0.18, 0.5, n=48), two_sided=True),
    "both sides, wound inward": lambda: mesh(*limb(0.18, 0.5, n=48, flip=True), two_sided=True),
    "tube": lambda: tube(0.5, 0.18),
    "cylinder": lambda: cylinder(0.18, 0.5),
    "loft": lambda: loft([[(0.18 * math.cos(a), 0.18 * math.sin(a)) for a in np.linspace(0, 2 * np.pi, 48)[:-1]]] * 2,
                         length=0.5),
    "sweep": lambda: sweep([(0.18 * math.cos(a), 0.18 * math.sin(a)) for a in np.linspace(0, 2 * np.pi, 48)[:-1]],
                           [(0, 0, 0), (0, 0, 0.5)]),
    "revolve": lambda: revolve([(0.18, 0), (0.18, 0.5)], sides=48),
    "thick": lambda: cut(cylinder(0.185, 0.5), cylinder(0.178, 0.6, at=(0, 0, -0.05))),
}


def dressed(jacket, bumps=()):
    """Trousers to the waist, legs out below the hem, and a jacket over them."""
    a = Asset("dressed")
    a.part(JACKETS[jacket](), group="jacket", material="cloth", at=(0, 0, 0.8))
    a.part(mesh(*limb(0.165, 0.3, bumps=bumps, n=64, open_=False)), group="trousers", material="cloth", at=(0, 0, 0.75))
    for side in (-1, 1):
        a.part(tube(0.85, (0.06, 0.08)), group="trousers", material="cloth", at=(side * 0.08, 0, 0))
    a.inside("trousers", "jacket", fit="worn")
    return a


@pytest.mark.parametrize("jacket", JACKETS)
def test_a_clean_figure_reports_nothing(jacket):
    """The legs leave by the hem, whether the jacket is open there or drawn with a flat end."""
    assert rows(dressed(jacket)) == []


@pytest.mark.parametrize("jacket", JACKETS)
def test_one_planted_fault_is_found_and_placed(jacket):
    (row,) = rows(dressed(jacket, bumps=[(30, 0.2, 0.03, 0.05)]))
    out = 0.195 - (0.185 if jacket == "thick" else 0.18)
    apex = (0.195 * math.cos(math.radians(30)), 0.195 * math.sin(math.radians(30)), 0.95)
    assert (row["inner"], row["part"], row["outer"], row["outer_part"]) == ("trousers", 1, "jacket", 0)
    assert near(row, apex) < 0.01, row
    assert row["out_m"] == pytest.approx(out, abs=0.002) and row["margin_m"] == 0.002
    assert "pose" not in row


def test_several_faults_are_a_row_each_worst_first():
    bumps = [(0.0, 0.3 * 13 / 39, 0.025), (118.125, 0.3 * 26 / 39, 0.035), (241.875, 0.3 * 20 / 39, 0.03)]
    found = rows(dressed("open mesh", bumps=[(*b, 0.03) for b in bumps]))  # each apex is a corner of the trousers
    assert [r["out_m"] for r in found] == pytest.approx([0.02, 0.015, 0.01], abs=5e-4)
    for row, (degrees, z, r) in zip(found, [(118.125, 0.95, 0.2), (241.875, 0.75 + 6 / 39, 0.195), (0, 0.85, 0.19)]):
        assert near(row, (r * math.cos(math.radians(degrees)), r * math.sin(math.radians(degrees)), z)) < 0.001, row


@pytest.mark.parametrize("out, wide", [(0.005, 0.008), (0.01, 0.008), (0.02, 0.012), (0.03, 0.016), (0.03, 0.02),
                                       (0.05, 0.02), (0.05, 0.05)])
def test_a_steep_bulge_is_found_measured_and_cleared(out, wide):
    def found(by=0.0):
        bumps = [(90, 0.25, 0.015 + out - by, wide)]
        return rows(pair(mesh(*limb(0.165, 0.5, n=240, m=121, bumps=bumps)), mesh(*limb(0.18, 0.5, n=48))))

    (row,) = found()
    assert near(row, (0, 0.18 + out, 0.25)) < 0.01
    assert row["out_m"] == pytest.approx(out, abs=max(0.001, out / 10))
    assert found(float(re.search(r"in there by ([\d.]+) mm", showing_message(row)).group(1)) / 1000) == []


BARE = mesh(*limb(0.165, 0.5, open_=False))


@pytest.mark.parametrize("shape, length, tip", [
    *((sphere(r), r, share * r) for r in (0.005, 0.02, 0.05) for share in (0.2, 0.8, 0.999, 1.0, 1.2, 1.9)),
    *((box(0.2, 0.04, 0.04), 0.1, tip) for tip in (0.005, 0.02, 0.05)),
    *((cylinder(0.006, 0.1, axis="+x"), 0.1, tip) for tip in (0.005, 0.05)),
    *((capsule(0.05, tip + 0.12, axis="+x"), tip + 0.12, tip) for tip in (0.02, 0.06, 0.3))])
def test_whatever_stands_out_of_a_side_is_found_however_far(shape, length, tip):
    """A ball, a box, a bolt and a limb, through the side of a jacket over a body, their tips this far out."""
    a = pair(BARE, mesh(*limb(0.18, 0.5, n=64, m=20)))
    a.part(shape, group="body", material="skin", at=(0.18 + tip - length, 0, 0.25))
    (row,) = rows(a)
    assert row["part"] == 2 and near(row, (0.18 + tip, 0, 0.25)) < 0.052  # anywhere on a flat end
    assert row["out_m"] == pytest.approx(tip, abs=max(0.0012, tip / 10))


@pytest.mark.parametrize("wall, wide, out, spots", [
    ((0.4, 0.3, 0.3), 0.012, 0.005, [(0, 0.1), (-0.1, -0.03), (0.07, 0.013)]),
    ((10.0, 6.0, 4.0), 0.1, 0.05, [(0, 1), (-3.3, -0.4), (2.17, 1.31)])])
def test_a_small_flat_fault_in_a_large_wall_is_not_stepped_over(wall, wide, out, spots):
    thick = 0.01 if wall[0] < 1 else 0.2
    for x, z in spots:
        (row,) = rows(pair(box(wide, 2 * thick + out, wide), cut(box(*wall), box(*(w - 2 * thick for w in wall))),
                           at=(x, wall[1] / 2 - thick + out / 2, z), fit="held"))
        assert row["out_m"] == pytest.approx(out, abs=1e-4)


@pytest.mark.parametrize("flip_out", [False, True])
@pytest.mark.parametrize("flip_in", [False, True])
@pytest.mark.parametrize("sides", [(False, False), (False, True), (True, False), (True, True)])
def test_which_way_a_sheet_is_wound_changes_nothing(flip_out, flip_in, sides):
    for radius, count in ((0.17, 1), (0.19, 0)):
        outer = mesh(*limb(radius, 0.5, flip=flip_out), two_sided=sides[0])
        inner = mesh(*limb(0.18, 0.4, flip=flip_in), two_sided=sides[1])
        assert len(rows(pair(inner, outer, at=(0, 0, 0.05)))) == count
    closed = [mesh(*limb(r, 0.5, flip=flip, open_=False)) for r, flip in ((0.18, flip_out), (0.19, flip_in))]
    assert len(rows(pair(closed[1], closed[0]))) >= 1


@pytest.mark.parametrize("by, out", [(0.002, None), (0.0045, None), (0.0105, 0.0005), (0.02, 0.01)])
def test_what_sinks_into_the_wall_of_a_thick_garment_does_not_show(by, out):
    """The wall is 10 mm thick, and the inner part goes this far into it or through it."""
    shell = cut(cylinder(0.19, 0.5, sides=64), cylinder(0.18, 0.6, at=(0, 0, -0.05), sides=64))
    found = rows(pair(mesh(*limb(0.17, 0.4, n=64, bumps=[(0, 0.4 * 20 / 39, 0.01 + by, 0.03)])), shell, at=(0, 0, 0.05)))
    assert [r["out_m"] for r in found] == ([] if out is None else [pytest.approx(out, abs=3e-4)])


def test_an_arm_through_a_closed_side_is_measured_by_what_is_beside_the_hole():
    """Out of the side at 0.4 m, and down, so that the hand hangs by the hip, below the hem too."""
    arm = sweep([(0.03 * math.cos(t), 0.03 * math.sin(t)) for t in np.linspace(0, 2 * np.pi, 13)[:-1]],
                [(0, 0, 0.4), (0.3, 0, 0.4), (0.4, 0, 0.3), (0.4, 0, -0.2)])
    (row,) = rows(pair(arm, mesh(*limb(0.18, 0.5))))
    assert 0.1 < row["out_m"] < 0.2 and row["near_m"][2] > 0.35


def test_an_arm_that_leaves_by_its_cuff_and_brushes_the_hip_is_no_fault():
    a = Asset("arm")
    a.part(mesh(*limb(0.18, 0.5)), group="jacket", material="cloth")
    a.part(mesh(*limb(0.03, 0.5, open_=False)), group="arm", material="skin", at=(0.28, 0, 0.5), turn=(0, 194, 0))
    a.inside("arm", "jacket", fit="worn")
    assert len(rows(a)) == 1  # with no sleeve, it is through the jacket's side
    a.part(tube(0.2, 0.045), group="jacket", material="cloth", at=(0.28, 0, 0.5), turn=(0, 194, 0))
    assert rows(a) == []


CASES = {"solid": lambda: box(0.4, 0.4, 0.4), "hollow": lambda: cut(box(0.4, 0.4, 0.4), box(0.38, 0.38, 0.38)),
         "crate": lambda: cut(box(0.4, 0.4, 0.4), box(0.38, 0.38, 0.4, at=(0, 0, 0.01)))}
HOLDS = {"solid": "set", "hollow": "held", "crate": "held"}  # the fit an author says for each
JARS = {"cylinder": lambda: cylinder(0.05, 0.2, at=(0, 0, -0.1)), "box": lambda: box(0.1, 0.1, 0.2),
        "capsule": lambda: capsule(0.05, 0.2, at=(0, 0, -0.1))}


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("jar", JARS)
def test_a_part_that_leans_out_of_a_side_is_always_a_row(case, jar):
    """No corner of it is over the hole, so how far it stands out is not measured."""
    for tilt in (5, 15, 45, 90):
        for x in (0.2, 0.22, 0.23):  # more than half out, at any tilt
            (row, *_) = rows(pair(JARS[jar](), CASES[case](), at=(x, 0.017, 0.013), turn=(0, tilt, 0), margin=0,
                                 fit=HOLDS[case]))
            assert row["part"] == 1 and row["outer_part"] == 0
            if row["out_m"] is None:
                assert row["near_m"][0] == pytest.approx(0.2, abs=0.001)


def test_a_leaning_bottle_s_warning_says_its_distance_was_not_measured():
    bottle = revolve([(0.04, 0), (0.04, 0.2), (0.015, 0.26), (0.015, 0.3)])
    crate = cut(box(0.4, 0.4, 0.3), box(0.38, 0.38, 0.3, at=(0, 0, 0.01)))
    (row,) = rows(pair(bottle, crate, at=(0.2 - 0.04 + 0.08 * 0.7, 0, -0.1), turn=(0, 15, 0), fit="held"))
    assert row["out_m"] is None and abs(row["near_m"][0] - 0.2) < 0.001
    assert re.fullmatch(r"body \(part 1\) shows through jacket \(part 0\): how far it stands out was not measured, at "
                        r"\([-\d., ]+\) m in the asset's frame\. Move body in there, or jacket out\. If it is meant to show, "
                        r"leave that part out of inside\(\)", showing_message(row)), showing_message(row)
    assert rows(pair(bottle, crate, at=(0.05, 0, -0.1), turn=(0, 15, 0), fit="held")) == []


def bottles(*placed, r=0.04):
    a = Asset("crate")
    a.part(cut(box(0.4, 0.4, 0.3), box(0.38, 0.38, 0.3, at=(0, 0, 0.01))), group="crate", material="wood")
    for at, tilt in placed:
        a.part(revolve([(r, 0), (r, 5 * r), (r * 3 / 8, 6.5 * r), (r * 3 / 8, 7.5 * r)]), group="bottles",
               material="glass", at=at, turn=(0, tilt, 0))
    a.inside("bottles", "crate", fit="held")
    return a


@pytest.mark.parametrize("placed, r", [
    ([((0.216, 0.1, -0.1), 15), ((0.2, -0.1, -0.1), 0)], 0.04),  # one leaning, one upright, out of the same side
    ([((0.216, 0.1, -0.1), 15), ((0, -0.2, -0.1), 0)], 0.04),  # out of the side and the front, which meet
    ([((0.216, 0.1, -0.1), 15), ((0.216, -0.1, -0.1), 15)], 0.04),
    ([((0.21, y, -0.1), 20) for y in (-0.1, 0, 0.1)], 0.02)])
def test_each_bottle_out_of_the_same_side_is_a_row_of_its_own(placed, r):
    assert sorted(row["part"] for row in rows(bottles(*placed, r=r))) == list(range(1, len(placed) + 1))


@pytest.mark.parametrize("sunk, out", [(0.001, None), (0.004, None), (0.02, 0.01)])
def test_what_sinks_into_an_open_tray_s_floor_is_measured_below_the_floor(sunk, out):
    """The floor is 10 mm thick, and its outward side is below: what is in the tray does not show."""
    tray = cut(box(0.5, 0.4, 0.1), box(0.48, 0.38, 0.1, at=(0, 0, 0.01)))
    for inner, middle in ((sphere(0.025), 0.025), (box(0.1, 0.1, 0.06), 0.03), (cylinder(0.1, 0.012), 0)):
        found = rows(pair(inner, tray, at=(0, 0, -0.04 + middle - sunk), fit="held"))
        assert [row["out_m"] for row in found] == ([] if out is None else [pytest.approx(out, abs=0.001)])
    notch = cut(box(0.4, 0.4, 0.4), box(0.2, 0.2, 0.5, at=(0.1, 0.1, 0)))  # not walled in: what is in the notch is out
    assert [row["out_m"] for row in rows(pair(box(0.1, 0.1, 0.1), notch, at=(0, 0.1, 0), fit="set"))] == [
        pytest.approx(0.05)]


@pytest.mark.parametrize("margin", [0, 0.002])
def test_an_inner_part_as_wide_as_its_open_outer_shows_nothing(margin):
    assert rows(pair(cylinder(0.1, 0.25), cylinder(0.1, 0.2), margin=margin)) == []


@pytest.mark.parametrize("arc", [60, 108, 150])
def test_a_narrow_curved_sheet_over_a_part_is_not_a_hollow(arc):
    """A shoulder guard: half a pipe, open at both sides, over an arm it does not touch."""
    turn, up = np.meshgrid(np.radians(np.linspace(90 - arc / 2, 90 + arc / 2, 40)), np.linspace(0, 0.2, 30))
    points = np.stack([0.07 * np.cos(turn), 0.07 * np.sin(turn), up], -1).reshape(-1, 3)
    k = np.arange(1200).reshape(30, 40)[:-1, :-1].ravel()
    faces = np.concatenate([np.stack([k, k + 1, k + 41], 1), np.stack([k, k + 41, k + 40], 1)])
    assert rows(pair(capsule(0.045, 0.3), mesh(points, faces, two_sided=True), at=(0, -0.01, -0.05))) == []


# The reviewers' probes, kept here so that no round loses one unseen. Outer and inner parts are lists of
# (shape, at, turn); ends are closed. Each case gives its rows' distances in mm, "row" for one row or more, "row or
# note" where it cannot tell, and [] for clean.


def made(outer, inner, fit, ends="closed"):
    a = Asset("made")
    for group, parts in (("outer", outer), ("inner", inner)):
        for shape, *place in parts:
            a.part(shape, group=group, material=group, at=place[0] if place else None,
                   turn=place[1] if len(place) > 1 else None)
    a.inside("inner", "outer", fit=fit, ends=ends)
    return a


def cushion(dimple, pitch=0.08, n=81, size=0.6, high=0.1):
    """A solid cushion, its top tufted with a pit every `pitch`."""
    x = np.linspace(-size / 2, size / 2, n)
    x, y = np.meshgrid(x, x)
    z = high - dimple * (np.cos(np.pi * x / pitch * 2) ** 2 * np.cos(np.pi * y / pitch * 2) ** 2) ** 4
    points = np.concatenate([np.stack([x, y, z], -1).reshape(-1, 3), np.stack([x, y, 0 * x], -1).reshape(-1, 3)])
    k = np.arange(n * n).reshape(n, n)
    a, b, c, d = k[:-1, :-1].ravel(), k[:-1, 1:].ravel(), k[1:, 1:].ravel(), k[1:, :-1].ravel()
    ring = np.concatenate([k[0, :-1], k[:-1, -1], k[-1, :0:-1], k[:0:-1, 0]])
    on = np.roll(ring, -1)
    faces = [np.stack([a, b, c], 1), np.stack([a, c, d], 1), np.stack([a, c, b], 1) + n * n,
             np.stack([a, d, c], 1) + n * n, np.stack([ring, ring + n * n, on], 1), np.stack([on, ring + n * n, on + n * n], 1)]
    return mesh(points, np.concatenate(faces))


def robot(proud):
    """Torso, arms, head and legs, the limbs standing `proud` in front of the chest."""
    return [(box(0.4, 0.24, 0.5),), (box(0.12, 0.24 + proud, 0.4), (0.26, -proud / 2, 0)),
            (box(0.12, 0.24 + proud, 0.4), (-0.26, -proud / 2, 0)), (box(0.2, 0.2 + proud, 0.2), (0, -proud / 2, 0.35)),
            (box(0.3, 0.24 + proud, 0.3), (0, -proud / 2, -0.4))]


def staves(n, wide, r=0.2):
    return [(box(0.02, wide, 0.5), (r * math.cos(k * 2 * math.pi / n), r * math.sin(k * 2 * math.pi / n), 0),
             (0, 0, k * 360 / n)) for k in range(n)]


def pocket(deep):
    return cut(box(0.4, 0.4, 0.2), box(0.2, 0.2, 0.1, at=(0, 0, 0.15 - deep)))


def door(sunk):
    return cut(box(0.8, 0.06, 1.6), box(0.68, 2 * sunk, 1.48, at=(0, -0.03, 0))) if sunk else box(0.8, 0.06, 1.6)


NOTCH = lambda: cut(box(0.4, 0.4, 0.4), box(0.2, 0.2, 0.5, at=(0.1, 0.1, 0)))  # noqa: E731
STAIR = lambda: cut(box(0.4, 0.4, 0.4), box(0.2, 0.4, 0.2, at=(0.1, 0, 0.1)))  # noqa: E731
CUPBOARD = lambda: cut(box(0.4, 0.4, 0.4), box(0.38, 0.4, 0.38, at=(0, -0.01, 0)))  # noqa: E731
CHEST = lambda: cut(box(0.6, 0.5, 0.6), box(0.56, 0.5, 0.27, at=(0, -0.02, 0.145)),  # noqa: E731
                    box(0.56, 0.5, 0.27, at=(0, -0.02, -0.145)))
DRAWER = lambda w=0.54: cut(box(w, 0.46, 0.2), box(w - 0.02, 0.44, 0.2, at=(0, 0, 0.01)))  # noqa: E731
PIPE = lambda: cut(cylinder(0.05, 1), cylinder(0.04, 0.98, at=(0, 0, 0.01)))  # noqa: E731
BLOCK = lambda: box(0.1, 0.1, 0.1)  # noqa: E731
PEG = lambda: cylinder(0.02, 0.25, axis="+x")  # noqa: E731
SHOE = lambda: cut(box(0.1, 0.28, 0.12), box(0.094, 0.274, 0.12, at=(0, 0, 0.025)))  # noqa: E731
FOOT = lambda: box(0.084, 0.251, 0.15, at=(0, 0, 0.05))  # noqa: E731
TRAY = lambda: cut(box(0.42, 0.36, 0.1), box(0.4, 0.34, 0.1, at=(0, 0, 0.01)))  # noqa: E731
CRATE = lambda: cut(box(0.4, 0.4, 0.3), box(0.38, 0.38, 0.3, at=(0, 0, 0.01)))  # noqa: E731
SHELVED = lambda: cut(box(0.6, 0.4, 0.8), box(0.56, 0.4, 0.37, at=(0, -0.02, 0.2)),  # noqa: E731
                      box(0.56, 0.4, 0.37, at=(0, -0.02, -0.2)))
FRAME, SPRING = (box(0.5, 0.5, 0.04), (0, 0, 0.04)), (lambda dimple: cylinder(0.008, 0.11 - dimple), (0, 0, 0))

PROBES = {
    "L notch, 10 through its x face": ([(NOTCH(),)], [(BLOCK(), (-0.04, 0.1, 0))], [10]),
    "L notch, 10 through its y face": ([(NOTCH(),)], [(BLOCK(), (0.1, -0.04, 0))], [10]),
    "L notch, through its corner": ([(NOTCH(),)], [(BLOCK(), (-0.04, -0.04, 0))], "row"),
    "stair, 10 up through the tread": ([(STAIR(),)], [(BLOCK(), (0.1, 0, -0.04))], [10]),
    "stair, through the riser": ([(STAIR(),)], [(BLOCK(), (-0.04, 0, 0.05))], "row"),
    "three steps, 10 up through the middle tread": (
        [(cut(box(0.6, 0.4, 0.6), box(0.4, 0.4, 0.4, at=(0.1, 0, 0.2)), box(0.2, 0.4, 0.2, at=(0.2, 0, 0))),)],
        [(BLOCK(), (0, 0, -0.04))], [10]),
    "U channel, 10 up into it and 15 out of its foot": (
        [(cut(box(0.4, 0.4, 0.2), box(0.2, 0.5, 0.15, at=(0, 0, 0.05))),)], [(BLOCK(), (0, 0, -0.065))], [10, 15]),
    "cupboard, inside": ([(CUPBOARD(),)], [(BLOCK(),)], []),
    "cupboard, 10 through the back": ([(CUPBOARD(),)], [(BLOCK(), (0, 0.16, 0))], [10]),
    "cupboard, 10 through the side": ([(CUPBOARD(),)], [(BLOCK(), (0.16, 0, 0))], [10]),
    "cupboard, 10 through the floor": ([(CUPBOARD(),)], [(BLOCK(), (0, 0, -0.16))], [10]),
    "cupboard, 10 through the top": ([(CUPBOARD(),)], [(BLOCK(), (0, 0, 0.16))], [10]),
    "cupboard, through side and back": ([(CUPBOARD(),)], [(BLOCK(), (0.16, 0.16, 0))], [14.14]),
    "cupboard, half out of its front": ([(CUPBOARD(),)], [(BLOCK(), (0, -0.2, 0))], []),
    "drawers shut": ([(CHEST(),)], [(DRAWER(), (0, -0.01, 0.13)), (DRAWER(), (0, -0.01, -0.16))], []),
    "drawers half out": ([(CHEST(),)], [(DRAWER(), (0, -0.25, 0.13)), (DRAWER(), (0, -0.25, -0.16))], []),
    "a drawer 20 too wide": ([(CHEST(),)], [(DRAWER(0.62), (0, -0.01, 0.13)), (DRAWER(), (0, -0.01, -0.16))], [10, 10]),
    # This drawer passes right through the divider: clean only under the old guess, a fault held (the place alone).
    "a drawer sunk into the divider": ([(CHEST(),)], [(DRAWER(), (0, -0.01, 0)), (DRAWER(), (0, -0.01, -0.16))], "row"),
    "a drawer sunk 4 into the divider": ([(CHEST(),)], [(DRAWER(), (0, -0.01, 0.106)), (DRAWER(), (0, -0.01, -0.16))], []),
    "a drawer through the floor": ([(CHEST(),)], [(DRAWER(), (0, -0.01, 0.13)), (DRAWER(), (0, -0.01, -0.215))], "row"),
    "pole in a closed pipe": ([(PIPE(),)], [(cylinder(0.02, 0.9), (0, 0, 0.05))], []),
    "pole 20 through the pipe's end": ([(PIPE(),)], [(cylinder(0.02, 1.0), (0, 0, 0.02))], [20]),
    "pole as wide as the bore, 10 past its end": ([(PIPE(),)], [(cylinder(0.04, 0.99), (0, 0, 0.02))], [10]),
    "pole leaning through the pipe's side": ([(PIPE(),)], [(cylinder(0.02, 0.9), (0, 0, 0.05), (4, 0, 0))], "row"),
    "robot, flush limbs, core 10 out of the chest": (robot(0), [(box(0.3, 0.2, 0.3), (0, -0.03, 0))], [10]),
    "robot, limbs 5 proud, core 10 out of the chest": (robot(0.005), [(box(0.3, 0.2, 0.3), (0, -0.03, 0))], [10]),
    "robot, limbs 100 proud, core inside": (robot(0.1), [(box(0.3, 0.2, 0.3),)], []),
    "5 mm pocket, core 10 up through its floor": ([(pocket(0.005),)], [(BLOCK(), (0, 0, 0.055))], [10]),
    "50 mm pocket, core 10 up beside it": ([(pocket(0.05),)], [(box(0.04, 0.04, 0.1), (0.15, 0.15, 0.06))], [10]),
    "flat cushion, spring 10 out": ([(cushion(0),)], [FRAME, (SPRING[0](0), SPRING[1])], [10]),
    "tufted cushion, spring 10 out between its pits": ([(cushion(0.02),)], [FRAME, (cylinder(0.008, 0.11), (0.04, 0.04, 0))],
                                                       "row"),
    "door, core 10 out of its face": ([(door(0),)], [(box(0.6, 0.02, 1.4), (0, -0.03, 0))], [10]),
    "door, core inside": ([(door(0.01),)], [(box(0.6, 0.02, 1.4),)], []),
    "16 staves, peg out of one's middle": (staves(16, 0.085), [(PEG(),)], [40]),
    "16 staves that meet, peg out at a seam": (staves(16, 0.078), [(PEG(), None, (0, 0, 180 / 16))], "row"),
    "16 staves that meet, peg out a quarter way": (staves(16, 0.078), [(PEG(), None, (0, 0, 180 / 32))], "row"),
    "12 staves, peg out a quarter way": (staves(12, 0.11), [(PEG(), None, (0, 0, 180 / 24))], "row"),
    "8 staves, peg out a quarter way": (staves(8, 0.17), [(PEG(), None, (0, 0, 180 / 16))], "row"),
    # The third pass's: rows now, though placed and measured at the far end (the catalogue's gap).
    "shoe, foot 10 out of its side": ([(SHOE(),)], [(FOOT(), (0.018, 0, 0))], "row"),
    "shoe, foot 10 out of its toe": ([(SHOE(),)], [(FOOT(), (0, 0.0245, 0))], "row"),
    "shoe, foot 10 out of its sole": ([(SHOE(),)], [(FOOT(), (0, 0, -0.045))], [10]),
    "shoe, foot out of its side and sole": ([(SHOE(),)], [(FOOT(), (0.018, 0, -0.045))], "row"),
    "shoe, foot out of its side and the sole's corner": ([(SHOE(),)], [(FOOT(), (0.014, 0, -0.03))], "row"),
    "board 10 too wide for its slot": ([(cut(box(0.4, 0.4, 0.2), box(0.36, 0.36, 0.16), box(0.3, 0.1, 0.03, at=(0, -0.2, 0))),)],
                                       [(box(0.32, 0.3, 0.02), (0, -0.2, 0))], "row"),
    "tray 20 too wide, in a cabinet": ([(CUPBOARD(),)], [(TRAY(), (0, -0.1, -0.05))], "row"),
    "tray 20 too wide, out of a cabinet's front": ([(CUPBOARD(),)], [(TRAY(), (0, -0.3, -0.05))], "row"),
    "plate through a 5 and a 60 mm wall": ([(cut(box(0.4, 0.4, 0.4), box(0.335, 0.39, 0.39, at=(0.0275, 0, 0))),)],
                                           [(box(0.5, 0.2, 0.01),)], "row"),
    "bottle upright through a crate's side and rim": ([(CRATE(),)], [(cylinder(0.04, 0.4), (0.17, 0, -0.1))], "row"),
    "bottle leaning 15 through a crate's rim": ([(CRATE(),)], [(cylinder(0.03, 0.4), (0.14, 0, -0.13), (0, 15, 0))], "row"),
    "bottle leaning 25 through a crate's rim": ([(CRATE(),)], [(cylinder(0.03, 0.4), (0.14, 0, -0.13), (0, 25, 0))], "row"),
    # The fourth pass's, silent at f1cfcfb. The pits' springs are measured short, 3 and 2 mm (the catalogue's gap).
    "robot, limbs 50 proud, core 10 out of the chest": (robot(0.05), [(box(0.3, 0.2, 0.3), (0, -0.03, 0))], [10]),
    "robot, limbs 100 proud, core 10 out of the chest": (robot(0.1), [(box(0.3, 0.2, 0.3), (0, -0.03, 0))], [10]),
    "20 mm pocket, core 10 up through its floor": ([(pocket(0.02),)], [(BLOCK(), (0, 0, 0.04))], [10]),
    "50 mm pocket, core 10 up through its floor": ([(pocket(0.05),)], [(BLOCK(), (0, 0, 0.01))], [10]),
    "20 mm pits, spring 10 out of one": ([(cushion(0.02),)], [FRAME, (SPRING[0](0.02), SPRING[1])], "row"),
    "30 mm pits, spring 10 out of one": ([(cushion(0.03),)], [FRAME, (SPRING[0](0.03), SPRING[1])], "row"),
    "16 overlapping staves, peg out at a seam": (staves(16, 0.085), [(PEG(), None, (0, 0, 180 / 16))], "row"),
    "16 overlapping staves, peg out a quarter way": (staves(16, 0.085), [(PEG(), None, (0, 0, 180 / 32))], "row"),
    "12 overlapping staves, peg out at a seam": (staves(12, 0.11), [(PEG(), None, (0, 0, 180 / 12))], "row"),
    "8 overlapping staves, peg out at a seam": (staves(8, 0.17), [(PEG(), None, (0, 0, 180 / 8))], "row"),
    "door, panel sunk 5, core 10 out of it": ([(door(0.005),)], [(box(0.6, 0.02, 1.4), (0, -0.025, 0))], [10]),
    "door, panel sunk 20, core 10 out of it": ([(door(0.02),)], [(box(0.6, 0.02, 1.4), (0, -0.01, 0))], [10]),
    "phone, board 3 up through the screen's floor": (
        [(cut(box(0.07, 0.15, 0.008), box(0.064, 0.14, 0.004, at=(0, 0, 0.004))),)],
        [(box(0.06, 0.13, 0.004), (0, 0, 0.003))], "row or note"),
    # The bolt's tip is 40 mm from the panel's floor, the door's nearest material.
    "car door, bolt out of its sunk panel": ([(cut(box(1.0, 0.08, 0.6), box(0.8, 0.03, 0.4, at=(0, -0.04, 0))),)],
                                             [(cylinder(0.01, 0.05, axis="-y"), (0, -0.015, 0))], [40]),
    "tray, plate sunk 4 into its floor": ([(cut(box(0.5, 0.4, 0.1), box(0.48, 0.38, 0.1, at=(0, 0, 0.01))),)],
                                          [(cylinder(0.1, 0.012), (0, 0, -0.044))], []),
    # The fifth pass's.
    "box robot, arms over the torso, rod 10 out of each arm's top": (
        [(box(0.4, 0.24, 0.5),), (box(0.3, 0.12, 0.12), (0.3, 0, 0.1)), (box(0.3, 0.12, 0.12), (-0.3, 0, 0.1))],
        [(box(0.36, 0.2, 0.46),), (box(0.8, 0.06, 0.06), (0, 0, 0.14))], [10, 10]),
    "cupboard with a shelf, box 85 through it": (
        [(cut(box(0.6, 0.4, 0.8), box(0.56, 0.4, 0.37, at=(0, -0.02, 0.2)), box(0.56, 0.4, 0.37, at=(0, -0.02, -0.2))),)],
        [(box(0.2, 0.2, 0.2),)], [85]),
    # Its rim is 10 mm from the chest's side: placed, and how far it stands out not measured (the catalogue's gap).
    "a drawer 40 up through the divider": ([(CHEST(),)], [(DRAWER(), (0, -0.01, -0.05))], "row"),
    # The sixth pass's, kept as they are at 68e0a6a9. The box 20 through the shelf's underside reads 25, and the drawer
    # 20 through the divider reads 10 and a row with no distance, its corner 10 mm from the chest's side.
    "cupboard with a shelf, box 20 through its underside": ([(SHELVED(),)], [(box(0.2, 0.2, 0.2), (0, 0, 0.06))], [25]),
    "cupboard with a shelf, box through it by the side wall": ([(SHELVED(),)], [(box(0.2, 0.2, 0.2), (0.17, 0, -0.02))],
                                                              [65]),
    "a drawer 5 through the divider": ([(CHEST(),)], [(DRAWER(), (0, -0.01, 0.085))], [5]),
    "a drawer 20 through the divider": ([(CHEST(),)], [(DRAWER(), (0, -0.01, 0.07))], "row"),
    "16 overlapping staves, peg 40 out at a seam": (staves(16, 0.085), [(PEG(), None, (0, 0, 180 / 16))],
                                                    [15.6, 39.1]),
    "plate 50 out of a 5 and a 60 mm wall": ([(cut(box(0.4, 0.4, 0.4), box(0.335, 0.39, 0.39, at=(0.0275, 0, 0))),)],
                                             [(box(0.5, 0.2, 0.01),)], [50, 50]),
}
SET = {"L notch, 10 through its x face", "L notch, 10 through its y face", "L notch, through its corner",
       "stair, 10 up through the tread", "stair, through the riser", "three steps, 10 up through the middle tread",
       "U channel, 10 up into it and 15 out of its foot", "flat cushion, spring 10 out",
       "tufted cushion, spring 10 out between its pits", "door, core 10 out of its face", "door, core inside",
       "phone, board 3 up through the screen's floor", "car door, bolt out of its sunk panel",
       *(k for k in PROBES if k.startswith(("robot", "box robot", "door, panel")) or "pocket" in k or "pits" in k)}
FIT = {k: "set" if k in SET else "held" for k in PROBES}  # the fit an author says: set into a solid, or held in a hollow


def found(outer, inner, expect, fit):
    checked = inside.checked(*drawn(made(outer, inner, fit)))
    got = sorted(r["out_m"] * 1000 for r in checked[0] if r["out_m"] is not None)
    if expect == "row or note":
        return bool(checked[0] or checked[1])
    if expect == "row":
        return bool(checked[0])
    return len(checked[0]) == len(expect) and got == pytest.approx(expect, abs=1)


@pytest.mark.parametrize("case", PROBES)
def test_the_reviewers_probes_keep_their_rows(case):
    assert found(*PROBES[case], FIT[case]), case


MISSES = {**JARS, "jar": lambda: revolve([(0.001, -0.1), (0.05, -0.1), (0.05, 0.06), (0.03, 0.1), (0.001, 0.1)]),
          "tube": lambda: tube(0.2, 0.05, at=(0, 0, -0.1))}


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("jar", MISSES)
def test_a_part_out_of_a_side_by_any_share_at_any_tilt_is_a_row(case, jar):
    """The miss grid: 5 to 95 per cent of the part's width out of the side, tilted."""
    for tilt in (0, 15, 60):
        bundle, record = drawn(pair(MISSES[jar](), CASES[case](), turn=(tilt * 0.37, tilt, 0), fit=HOLDS[case]))
        x = inside.body(bundle, record, [1]).verts[:, 0]
        for share in (0.05, 0.5, 0.95):
            at = (0.2 - (x.max() - share * np.ptp(x)), 0.017, 0.013)
            assert rows(pair(MISSES[jar](), CASES[case](), at=at, turn=(tilt * 0.37, tilt, 0), margin=0, ends="closed",
                             fit=HOLDS[case])), (tilt, share)


@pytest.mark.parametrize("dress, grow, arms, make, rest, posed", [
    ("tee", 0.008, "A", "mesh", 0, 0), ("long", 0.02, "T", "mesh", 0, 0), ("trousers", 0.02, "A", "mesh", 0, 0),
    ("vest", 0.008, "A", "mesh", 2, 0), ("long", 0.012, "A", "tube", 0, 6), ("trousers", 0.004, "A", "mesh", 0, 2)])
def test_figures_in_clothes_give_their_rows_at_rest_and_in_poses(dress, grow, arms, make, rest, posed):
    """A vest has no armholes, so the arms are through its sides. Thick tube() sleeves are through when the elbows bend
    130 degrees, and 4 mm trousers when a thigh goes back 60."""
    from helpers.figures import figure

    found = rows(figure(dress, grow, arms, make))
    assert (sum("pose" not in r for r in found), sum("pose" in r for r in found)) == (rest, posed)


@pytest.mark.parametrize("wall", [0.003, 0.01])
@pytest.mark.parametrize("out, wide", [(0.01, 0.02), (0.03, 0.02), (0.03, 0.04)])
def test_a_bulge_at_the_hem_of_a_thick_garment_is_measured_beside_its_wall(wall, out, wide):
    """The trousers hang 15 cm below the hem. They are not the distance."""
    jacket = cut(cylinder(0.19, 0.5, sides=96), cylinder(0.19 - wall, 0.6, at=(0, 0, -0.05), sides=96))
    for z in (0.06, 0.02, 0.01, 0.0):
        bumps = [(90, z + 0.15, 0.015 + out, wide)]
        (row,) = rows(pair(mesh(*limb(0.175, 0.55, n=160, m=111, bumps=bumps)), jacket, at=(0, 0, -0.15)))
        assert near(row, (0, 0.19 + out, z)) < 0.04, (z, row)
        assert row["out_m"] is None or out * 0.8 < row["out_m"] < out * 1.1, (z, row)
    bumps = [(90, 0.15 - 0.06, 0.015, 0.02)]  # past the hem, and no wider than the jacket
    assert rows(pair(mesh(*limb(0.175, 0.55, n=160, m=111, bumps=bumps)), jacket, at=(0, 0, -0.15))) == []


def shell(radius, wall=0.006, length=0.5, n=60):
    """A closed garment of one part, drawn round: its outside's radius at each height, and its wall inside that."""
    z = np.linspace(0, length, n)
    r = radius(z)
    return revolve([(float(a), float(b)) for a, b in zip(r, z)] + [(float(a - wall), float(b)) for a, b in zip(r[::-1], z[::-1])])


@pytest.mark.parametrize("radius, body, z", [
    (lambda z: 0.17 - 0.03 * np.exp(-((z - 0.25) / 0.08) ** 2), 0.13, 0.25),  # a bodice drawn in at the waist
    (lambda z: np.where(z < 0.03, 0.075, 0.06), 0.045, 0.3),  # a sleeve with a cuff band
    (lambda z: 0.17 + 0 * z, 0.155, 0.25)])
def test_a_closed_garment_whose_outside_is_not_straight_shows_what_comes_through(radius, body, z):
    """The fifth pass's: the body 10 mm out."""
    garment = shell(radius)
    assert rows(pair(mesh(*limb(body, 0.5, n=96, m=80, open_=False)), garment)) == []
    out = float(radius(np.array([z]))[0]) + 0.01 - body
    (row,) = rows(pair(mesh(*limb(body, 0.5, n=128, m=100, bumps=[(0, z, out, 0.03)], open_=False)), garment))
    assert row["out_m"] == pytest.approx(0.01, abs=0.0015)


def test_a_bulge_by_a_rolled_band_at_a_hem_shows():
    """A 4 mm garment with a band 20 mm proud at its hem; the bulges stand 30 mm out of its wall, and by the band less."""
    band = cut(revolve([(0, 0), (0.21, 0), (0.21, 0.03), (0.19, 0.03), (0.19, 0.5), (0, 0.5)]),
               cylinder(0.186, 0.6, at=(0, 0, -0.05)))
    for z, out in ((0.3, 0.03), (0.08, 0.03), (0.05, None), (0.02, None)):
        bumps = [(40, z + 0.15, 0.07, 0.03)]
        (row,) = rows(pair(mesh(*limb(0.15, 0.55, n=128, m=140, bumps=bumps)), band, at=(0, 0, -0.15)))
        assert out is None or row["out_m"] == pytest.approx(out, abs=0.002), (z, row)


def thick(radius, length, wall=0.008):
    return cut(cylinder(radius + wall, length), cylinder(radius, length + 0.1, at=(0, 0, -0.05)))


@pytest.mark.parametrize("arm, torso, out", [(None, 0, None), (180, 0, 0.01), (None, 0.025, 0.007)])
def test_a_jacket_of_cut_tubes_shows_an_arm_or_the_torso_between_them(arm, torso, out):
    """An arm 10 mm out of its sleeve toward the torso, or the torso 7 mm out under the arm."""
    a = Asset("jacket")
    a.part(thick(0.16, 0.5), group="jacket", material="cloth")
    a.part(mesh(*limb(0.15, 0.5, n=96, m=80, bumps=[(0, 0.25, torso, 0.04)] if torso else [], open_=False)),
           group="body", material="skin")
    for s in (1, -1):
        bumps = [(arm, 0.2, 0.028, 0.03)] if arm is not None and s == 1 else []
        a.part(thick(0.055, 0.4), group="jacket", material="cloth", at=(s * 0.27, 0, 0.05))
        a.part(mesh(*limb(0.045, 0.4, n=64, m=60, bumps=bumps, open_=False)), group="body", material="skin",
               at=(s * 0.27, 0, 0.05))
    a.inside("body", "jacket", fit="worn")
    assert [r["out_m"] for r in rows(a)] == ([] if out is None else [pytest.approx(out, abs=0.0015)])


@pytest.mark.parametrize("out", [0, 0.007])
def test_trousers_of_cut_tubes_show_each_inner_thigh(out):
    """Two legs 18 mm apart, each thigh this far out toward the other."""
    a = Asset("trousers")
    for s in (1, -1):
        bumps = [(90 + 90 * s, 0.3, out + 0.011, 0.04)] if out else []  # toward the other leg
        a.part(thick(0.075, 0.7, 0.006), group="trousers", material="cloth", at=(s * 0.09, 0, 0))
        a.part(mesh(*limb(0.07, 0.7, n=64, m=60, bumps=bumps, open_=False)), group="body", material="skin",
               at=(s * 0.09, 0, 0))
    a.inside("body", "trousers", fit="worn")
    assert [r["out_m"] for r in rows(a)] == [pytest.approx(out, abs=0.0015)] * (2 if out else 0)


@pytest.mark.parametrize("tilt", [0, 8, 15])
def test_a_bottle_mostly_out_of_a_crate_s_side_is_shown_on_the_side(tilt):
    """Four fifths of it out: what shows is on the crate's side, not inside the crate."""
    bottle = revolve([(0.04, 0), (0.04, 0.2), (0.015, 0.26), (0.015, 0.3)])
    found = rows(pair(bottle, CRATE(), at=(0.2 - 0.04 + 0.08 * 0.8, 0, -0.1), turn=(0, tilt, 0), fit="held"))
    assert found and all(row["near_m"][0] > 0.199 for row in found), found


def crate(wall):
    return cut(box(0.4, 0.4, 0.3), box(0.4 - 2 * wall, 0.4 - 2 * wall, 0.3, at=(0, 0, 0.01)))


@pytest.mark.parametrize("wall", [0.01, 0.02])
@pytest.mark.parametrize("sunk", [0.001, 0.002, 0.005])
def test_a_bottle_taller_than_its_crate_sunk_into_a_side_wall_is_clean(wall, sunk):
    """The rim's top is the wall's end, not its far side: nothing is measured from it (68e0a6a9: 168 mm at the top)."""
    bottle = revolve([(0.04, 0), (0.04, 0.315), (0.015, 0.3825), (0.015, 0.45)])
    assert rows(pair(bottle, crate(wall), at=(0.2 - wall - 0.04 + sunk, 0, -0.14), fit="held")) == []


@pytest.mark.parametrize("wall", [0.01, 0.02])
@pytest.mark.parametrize("sunk", [0.001, 0.002, 0.005])
def test_a_box_carton_taller_than_its_crate_sunk_into_a_side_wall_is_clean(wall, sunk):
    """The same of a box, whose triangles span its whole face: two a side, 80 mm across."""
    carton = box(0.08, 0.08, 0.45, at=(0, 0, 0.225))
    assert rows(pair(carton, crate(wall), at=(0.2 - wall - 0.04 + sunk, 0, -0.14), fit="held")) == []


@pytest.mark.parametrize("wall, at, turn", [(0.03, (0.15, 0, -0.1), None),  # upright, 20 into a 30 mm wall
                                            (0.01, (0.14, 0, -0.13), (0, 5, 0)),  # leaning, 4 into the wall at the rim
                                            (0.03, (0.14, 0, -0.13), (0, 5, 0))])  # and 24 into a 30 mm one
def test_a_bottle_in_a_thick_wall_up_to_the_rim_is_clean(wall, at, turn):
    assert rows(pair(cylinder(0.04 if turn is None else 0.03, 0.4), crate(wall), at=at, turn=turn,
                     fit="held")) == []


def test_a_pencil_sunk_into_a_cup_s_wall_and_out_of_its_top_is_clean():
    cup = cut(cylinder(0.04, 0.1), cylinder(0.037, 0.1, at=(0, 0, 0.004)))
    assert rows(pair(cylinder(0.004, 0.18), cup, at=(0.033, 0, 0.004), fit="held")) == []  # touching
    assert rows(pair(cylinder(0.004, 0.18), cup, at=(0.034, 0, 0.004), fit="held")) == []  # 1 mm into the wall


@pytest.mark.parametrize("wall", [0.01, 0.03])
def test_a_ball_through_a_side_wall_at_the_rim_is_found_at_the_wall(wall):
    """10 mm out of the wall's outside, just below the rim. It is measured above the rim to the rim's outer edge, 25 mm
    (the catalogue's far end); 68e0a6a9 placed it inside the crate, 100 mm from the fault."""
    (row,) = rows(pair(sphere(0.05), crate(wall), at=(0.16, 0, 0.15), fit="held"))
    assert row["near_m"][0] >= 0.19 and abs(row["near_m"][2] - 0.15) <= 0.03 and 0.01 <= row["out_m"] <= 0.03, row


@pytest.mark.parametrize("y", [-0.1, -0.2, -0.3])
@pytest.mark.parametrize("wide, z", [(0.42, -0.05), (0.36, -0.16)])  # 20 too wide; 30 too low
def test_a_tray_pulled_out_of_an_open_cabinet_shows_where_it_goes_through_a_wall(y, wide, z):
    """The tray stands 10 mm out of the cabinet's sides or floor: 10 mm, there, and not its front end, 80 to 280 mm off
    in the open (68e0a6a9)."""
    tray = cut(box(wide, 0.36, 0.1), box(wide - 0.02, 0.34, 0.1, at=(0, 0, 0.01)))
    (row,) = rows(pair(tray, CUPBOARD(), at=(0, y, z), fit="held"))
    assert row["out_m"] == pytest.approx(0.01, abs=0.001) and row["near_m"][1] >= -0.2, row


@pytest.mark.parametrize("out, z", [(0, 0.25), (0.01, 0.25), (0.01, 0.35)])
def test_an_arm_out_of_its_sleeve_under_a_closed_bodice_s_shoulders_shows(out, z):
    """The bodice flares from 160 to 260 mm round at its shoulders, so its hull goes over the sleeves' inner sides, but
    nothing of it covers them: an arm 10 mm out toward the waist is found."""
    a = Asset("bodice")
    a.part(cut(revolve([(0.168, 0), (0.168, 0.4), (0.268, 0.45), (0.268, 0.5)]),
               revolve([(0.16, -0.05), (0.16, 0.4), (0.26, 0.45), (0.26, 0.55)])), group="jacket", material="cloth")
    a.part(mesh(*limb(0.15, 0.5, n=96, m=80, open_=False)), group="body", material="skin")
    for s in (1, -1):
        bumps = [(180, z, out + 0.018, 0.03)] if out and s == 1 else []
        a.part(thick(0.055, 0.4), group="jacket", material="cloth", at=(s * 0.27, 0, -0.02))
        a.part(mesh(*limb(0.045, 0.4, n=64, m=60, bumps=bumps, open_=False)), group="body", material="skin",
               at=(s * 0.27, 0, -0.02))
    a.inside("body", "jacket", fit="worn")
    assert [r["out_m"] for r in rows(a)] == ([pytest.approx(out, abs=0.0015)] if out else [])


CUP = lambda: cut(cylinder(0.1, 0.2), cylinder(0.097, 0.2, at=(0, 0, 0.025)))  # noqa: E731  walls 3 mm, base 25


@pytest.mark.parametrize("side, below, out, corner", [(0, 0.03, 0.0301, (0.1, 0.02, -0.03)),
                                                      (0.02, 0.03, 0.0371, (0.12, 0.02, -0.03)),
                                                      (0.005, 0.03, 0.0308, (0.105, 0.02, -0.03)),
                                                      (0.005, 0.01, 0.0122, (0.105, 0.02, -0.01))])
def test_a_box_through_a_cup_s_thick_base_is_measured_at_its_bottom_corner(side, below, out, corner):
    """It comes in by the floor and out through the base's underside, the face opposite: a far side, however thick the
    base beside the 3 mm walls (e49fae17 took it for a wall's end, 10.5 mm for 30)."""
    found = rows(pair(box(0.04, 0.04, 0.08, at=(0.08 + side, 0, 0.04 - below)), CUP(), fit="held", ends="closed"))
    assert [r["out_m"] for r in found] == [pytest.approx(out, abs=0.0005)], found
    assert near(found[0], corner) < 0.002 or near(found[0], (corner[0], -corner[1], corner[2])) < 0.002, found


def test_a_peg_through_a_cup_s_wall_and_base_is_measured_at_its_far_end():
    peg = cylinder(0.01, 0.2, at=(0, 0, -0.1))
    (row,) = rows(pair(peg, CUP(), at=(0.08, 0, 0.03), turn=(0, -45, 0), fit="held", ends="closed"))
    assert row["out_m"] == pytest.approx(0.0669, abs=0.0005) and near(row, (0.1578, 0, -0.0336)) < 0.002, row


@pytest.mark.parametrize("outer, inner, at, out", [
    (cut(box(0.4, 0.4, 0.3), box(0.38, 0.38, 0.3, at=(0, 0, 0.05))), box(0.1, 0.1, 0.1), (0, 0, -0.11), 0.01),
    (cut(box(0.4, 0.4, 0.3), box(0.38, 0.38, 0.3, at=(0, 0, 0.05))), box(0.1, 0.1, 0.1), (0.13, 0, -0.11), 0.01),
    (cut(box(0.5, 0.4, 0.1), box(0.49, 0.39, 0.1, at=(0, 0, 0.025))), sphere(0.025), (0, 0, -0.035), 0.01),
    (CUP(), box(0.03, 0.03, 0.06), (0.07, 0, 0.02), 0.01)])  # a crate's floor 50, a tray's 25, a cup's edge
def test_what_goes_through_a_thick_floor_is_measured_below_it(outer, inner, at, out):
    """Floors five times as thick as the walls: a crate's, a tray's, and a cup's base near its edge."""
    found = rows(pair(inner, outer, at=at, fit="held", ends="closed"))
    assert [r["out_m"] for r in found] == [pytest.approx(out, abs=0.0005)], found


def tucked(leg_top=0.7, hip=(0.65, 0.8), hip_r=0.165):
    """Trousers of two cut() legs and a cut() seat from 0.65 to 0.8 m, worn: the body's legs and hip in them."""
    a = Asset("tucked")
    for s in (1, -1):
        a.part(thick(0.075, leg_top, 0.006), group="trousers", material="cloth", at=(s * 0.09, 0, 0))
        a.part(mesh(*limb(0.07, 0.7, n=64, m=40, open_=False)), group="body", material="skin", at=(s * 0.09, 0, 0))
    a.part(thick(0.17, 0.15, 0.006), group="trousers", material="cloth", at=(0, 0, 0.65))
    a.part(mesh(*limb(hip_r, hip[1] - hip[0], n=64, m=40, open_=False)), group="body", material="skin",
           at=(0, 0, hip[0]))
    a.inside("body", "trousers", fit="worn")
    return a


@pytest.mark.parametrize("options", [{}, {"hip": (0.65, 0.82)}, {"hip": (0.65, 0.9)}, {"hip_r": 0.07},  # tucked 50
                                     {"leg_top": 0.65}, {"hip": (0.7, 0.8)}])  # the legs stop at the seat; the hip above
def test_trouser_legs_tucked_into_the_seat_are_under_it(options):
    """What the seat goes round of the legs is under it: the hip that crosses their walls there shows nothing (68e0a6a9:
    100 mm at the waist)."""
    assert rows(tucked(**options)) == []


def test_a_hip_below_the_seat_stands_out_of_the_legs():
    """The hip, 165 mm round the middle, hangs from 0.62 m, 30 mm below the seat. There it crosses each leg's outside,
    81 mm round x = 90 mm, 14 degrees either side of the leg's line, and in front and behind stands 188 mm from the
    legs' middles, 107 mm outside them, bare: a row below the seat is right."""
    found = rows(tucked(hip=(0.62, 0.82)))
    assert found and all(row["near_m"][2] < 0.65 for row in found), found


def test_held_a_part_sunk_into_a_floor_or_a_lid_s_top_shows_nothing():
    """A tray's floor and a lid's top are walled in, so what sinks into them shows nothing; 3 mm through the lid's top
    shows 3. Worn would not see them so: worn is for clothes (the catalogue says so)."""
    fit = "held"
    tray = cut(box(0.5, 0.4, 0.1), box(0.48, 0.38, 0.1, at=(0, 0, 0.01)))
    assert rows(pair(sphere(0.025), tray, at=(0, 0, -0.04 + 0.025 - 0.002), fit=fit)) == []
    bottle = revolve([(0.04, 0), (0.04, 0.2), (0.015, 0.26), (0.015, 0.3)])
    assert rows(pair(bottle, CRATE(), at=(0, 0, -0.142), fit=fit)) == []
    for top, out in ((0.134, []), (0.138, [pytest.approx(0.003, abs=0.0005)])):
        a = Asset("jar")
        a.part(revolve([(0.04, 0), (0.04, 0.1), (0.03, 0.11), (0.0, 0.11)]), group="jar", material="glass")
        a.part(revolve([(0.0, 0.1), (0.031, 0.1), (0.031, top), (0, top)]), group="neck", material="glass")
        a.part(cut(cylinder(0.036, 0.025, at=(0, 0, 0.11)), cylinder(0.033, 0.022, at=(0, 0, 0.11))), group="lid",
               material="metal")
        a.inside("neck", "lid", fit=fit)
        assert [r["out_m"] for r in rows(a)] == out, top


@pytest.mark.parametrize("wide, through, out", [(0.03, 0.005, 0.0044), (0.03, 0.01, 0.0089), (0.05, 0.005, 0.0048),
                                                (0.05, 0.01, 0.0097)])
def test_a_body_through_a_dimple_in_a_closed_jacket_is_found(wide, through, out):
    """A capped jacket 180 mm round, a dimple pressed in until the body, 165 round, shows this far through it: as at
    68e0a6a9. A dimple is no floor of a hollow, worn."""
    jacket = mesh(*limb(0.18, 0.5, n=128, m=120, bumps=[(0, 0.25, -(0.015 + through), wide)], open_=False))
    found = rows(pair(mesh(*limb(0.165, 0.48, n=128, m=60, open_=False)), jacket, at=(0, 0, 0.01)))
    assert [r["out_m"] for r in found] == [pytest.approx(out, abs=0.0003)] and near(found[0], (0.165, 0, 0.25)) < 0.006


def test_a_body_through_one_dimple_of_a_quilted_closed_jacket_is_found():
    """Four rows of six dimples 25 mm wide, all short of the body but one, which it comes 5 mm through: 4.5, as at
    68e0a6a9."""
    bumps = [(i * 60, z, -(0.015 + 0.005 if (i, k) == (0, 1) else 0.009), 0.025) for i in range(6)
             for k, z in enumerate((0.1, 0.2, 0.3, 0.4))]
    jacket = mesh(*limb(0.18, 0.5, n=160, m=160, bumps=bumps, open_=False))
    found = rows(pair(mesh(*limb(0.165, 0.48, n=128, m=60, open_=False)), jacket, at=(0, 0, 0.01)))
    assert [r["out_m"] for r in found] == [pytest.approx(0.0045, abs=0.0003)]


def test_a_body_through_a_dent_in_a_closed_jacket_of_96_sides_is_found():
    """The reviewer's random case 35, unturned: a dent 48 mm wide that the trousers come 8.9 mm through. 8.6, as at
    68e0a6a9; reading a dent's faces as walled in, worn, lost it."""
    jacket = mesh(*limb(0.18, 0.5, n=96, m=50, bumps=[(0, 0.25, -(0.015 + 0.00892), 0.0481)], open_=False))
    found = rows(pair(mesh(*limb(0.165, 0.5, n=160, m=140)), jacket))
    assert [r["out_m"] for r in found] == [pytest.approx(0.0086, abs=0.0003)] and near(found[0], (0.165, 0, 0.25)) < 0.006


def test_a_body_through_a_dimple_in_a_cut_shell_jacket_is_found():
    """A capped jacket cut by one 6 mm smaller and longer at both ends, a dimple 50 mm wide pressed into both until the
    body comes 10 mm through: 9.7, as at 68e0a6a9."""
    outer = mesh(*limb(0.18, 0.5, n=128, m=120, bumps=[(0, 0.25, -0.025, 0.05)], open_=False))
    points, faces = limb(0.174, 0.6, n=128, m=140, bumps=[(0, 0.30, -0.025, 0.05)], open_=False)
    jacket = cut(outer, mesh(points - [0, 0, 0.05], faces))
    found = rows(pair(mesh(*limb(0.165, 0.48, n=128, m=60, open_=False)), jacket, at=(0, 0, 0.01)))
    assert [r["out_m"] for r in found] == [pytest.approx(0.0097, abs=0.0003)] and near(found[0], (0.165, 0, 0.25)) < 0.006


def test_a_hand_worn_in_a_solid_glove_gets_no_note():
    """A glove may be modelled solid over the hand: worn, all of the hand in its material is no mismatch."""
    a = pair(box(0.06, 0.03, 0.1), box(0.072, 0.042, 0.112), fit="worn")
    assert rows(a) == [] == notes(a)


def test_the_fit_is_said_and_one_that_plainly_does_not_match_gets_a_note():
    a = Asset("fit")
    a.part(box(0.2, 0.2, 0.2), group="case", material="wood")
    a.part(box(0.1, 0.1, 0.1), group="lining", material="cloth")
    for fit in ({}, {"fit": "inside"}):
        with pytest.raises(ValueError, match="'worn' for clothes over a body, 'set' for a part set into a solid"):
            a.inside("lining", "case", **fit)
    a.inside("lining", "case", fit="held")  # all of it in the box's material
    assert notes(a) == ["inside() was told lining (part 1) is held in a hollow of the parts round it, but almost all "
                        "of it is in their material. Check fit=: 'set' for a part set into the other's material, "
                        "'held' for one held in a hollow of it, 'worn' for clothes over a body"]
    a._inside = []
    a.inside("lining", "case", fit="set")
    assert notes(a) == [] and rows(a) == []
    assert any("is set into the parts round it, but almost none of it is in their material" in note
               for note in notes(pair(box(0.1, 0.1, 0.1), CRATE(), at=(0, 0, -0.092), fit="set")))  # 2 mm in the floor


@pytest.mark.parametrize("way, outer", [
    ((0, -1, 0), cut(box(0.4, 0.4, 0.4), box(0.38, 0.4, 0.38, at=(0, -0.01, 0)))),  # in front of a cabinet
    ((0, 0, 1), CASES["crate"]()),  # above a crate
    ((0, 0, 1), cut(cylinder(0.2, 0.4, at=(0, 0, -0.2)), cylinder(0.19, 0.5, at=(0, 0, -0.25))))])  # past a pipe's end
def test_a_part_straight_out_of_an_opening_is_wholly_outside(way, outer):
    for gap in (0.1, 0.35):
        (row,) = rows(pair(box(0.1, 0.1, 0.1), outer, at=tuple((0.25 + gap) * k for k in way), fit="held"))
        assert row["wholly_outside"] and row["out_m"] == pytest.approx(gap, abs=0.15)
    assert rows(pair(box(0.1, 0.1, 0.1), outer, fit="held")) == [] == notes(pair(box(0.1, 0.1, 0.1), outer, fit="held"))


def test_the_rest_of_an_arm_past_its_sleeve_is_not_noted():
    a = Asset("arm")
    a.part(tube(0.2, 0.06), group="sleeve", material="cloth")
    a.part(mesh(*limb(0.05, 0.28, open_=False)), group="arm", material="skin")
    a.part(mesh(*limb(0.05, 0.25, open_=False)), group="arm", material="skin", at=(0, 0, 0.28))
    a.part(box(0.05, 0.05, 0.1), group="hand", material="skin", at=(0, 0, 0.58))
    a.part(box(0.05, 0.05, 0.1), group="ring", material="metal", at=(0, 0, 0.9))
    a.inside(["arm"], "sleeve", fit="worn")
    assert rows(a) == [] == notes(a)  # it meets the arm in the sleeve
    a._inside = []
    a.inside(["arm", "hand"], "sleeve", fit="worn")  # and no hand is in it
    (note,) = notes(a)
    assert note.startswith("inside() did not judge hand (part 3): nothing of it is inside")
    a._inside = []
    a.inside(["arm", "ring"], "sleeve", fit="worn")
    assert "did not judge ring (part 4)" in notes(a)[0]


def test_a_part_with_nothing_inside_is_a_row():
    a = cased(0.1)
    a.part(box(0.1, 0.1, 0.1), group="stray", material="cloth", at=(1, 0, 0))
    a.inside("stray", "case", fit="set")
    (row,) = rows(a)
    assert row["wholly_outside"] and row["out_m"] == pytest.approx(0.85) and row["part"] == 2
    assert showing_message(row) == (f"stray (part 2) is wholly outside case (part 0): nearest at ({row['near_m'][0]:g}, "
                                    f"{row['near_m'][1]:g}, {row['near_m'][2]:g}) m in the asset's frame, 850 mm away. "
                                    "Move stray inside. If it is meant to be there, leave it out of inside()")
    a._inside = a._inside[:1]  # as it says
    assert rows(a) == []
    a._inside = []
    a.inside(["stray", "lining"], "case", fit="set")  # only a piece of it: a note
    assert rows(a) == []
    (note,) = notes(a)
    assert note.startswith("inside() did not judge stray (part 2): nothing of it is inside")


def test_the_two_names_swapped_by_mistake_are_reported():
    (row,) = rows(pair(mesh(*limb(0.18, 0.5)), BARE))
    assert row["out_m"] == pytest.approx(0.015, abs=1e-3)


def test_fits_that_are_meant_to_touch_are_clean_with_no_margin():
    ring = cut(cylinder(0.05, 0.1, sides=48), cylinder(0.03, 0.2, at=(0, 0, -0.05), sides=48))
    assert rows(pair(cylinder(0.03, 0.3, sides=48), ring, at=(0, 0, -0.1), margin=0, fit="held")) == []  # a pole in a bush
    drawer = cut(box(0.4, 0.4, 0.2), box(0.38, 0.4, 0.18, at=(0, -0.01, 0)))
    assert rows(pair(box(0.378, 0.39, 0.178), drawer, at=(0, -0.005, 0), margin=0, fit="held")) == []  # its front flush


def cased(size, case=None, **options):
    """A lining set into a solid box, or held in a hollow case."""
    a = Asset("cased")
    a.part(case or box(0.2, 0.2, 0.2), group="case", material="wood")
    a.part(size if not isinstance(size, float) else box(size, 0.1, 0.1), group="lining", material="cloth")
    a.inside("lining", "case", fit="set" if case is None else "held", **options)
    return a


@pytest.mark.parametrize("width, margin, out", [
    (0.19, 0.002, None), (0.1961, 0.002, -0.00195), (0.1955, 0.002, None), (0.1955, 0.003, -0.00225),
    (0.1955, 0.0, None), (0.2, 0.0, None), (0.2004, 0.0, 0.0002), (0.21, 0.0, 0.005), (0.21, 0.002, 0.005)])
def test_the_margin_is_how_near_the_surface_it_may_come(width, margin, out):
    found = rows(cased(width, margin=margin))
    if out is None:
        assert found == []
        return
    assert len(found) == 2  # one at each side of the box
    for row in found:
        assert row["out_m"] == pytest.approx(out, abs=2e-5) and row["margin_m"] == margin
        assert abs(row["near_m"][0]) == pytest.approx(width / 2, abs=1e-4)


def test_a_fault_in_the_middle_of_a_large_triangle():
    """No corner of either part is out: the inner box's flat side passes through a dent in the outer sheet."""
    n = 41
    x, z = np.meshgrid(np.linspace(-0.5, 0.5, n), np.linspace(-0.5, 0.5, n))
    y = -0.02 + 0.03 * np.exp(-((x - 0.2) ** 2 + (z - 0.1) ** 2) / 0.05 ** 2)
    points = np.stack([x, y, z], axis=2).reshape(-1, 3)
    faces = [t for j in range(n - 1) for i in range(n - 1)
             for t in [(j * n + i, j * n + i + 1, (j + 1) * n + i + 1), (j * n + i, (j + 1) * n + i + 1, (j + 1) * n + i)]]
    a = Asset("dented")
    a.part(box(2.0, 0.2, 2.0, at=(0, 0.1, 0)), group="body", material="cloth")
    a.part(mesh(points, np.array(faces)), group="cover", material="cloth")
    a.inside("body", "cover", fit="worn")
    (row,) = rows(a)
    assert near(row, (0.2, 0.0, 0.1)) < 0.01 and row["out_m"] == pytest.approx(0.01, abs=0.001)
    b = Asset("bumped")  # and the other way about: the outer box's flat side, with a bump of a sheet through its middle
    b.part(box(2.0, 0.2, 2.0, at=(0, 0.1, 0)), group="cover", material="cloth")
    b.part(mesh(points * (1, -1, 1), np.array(faces)), group="sheet", material="cloth")
    b.inside("sheet", "cover", fit="set")
    (row,) = rows(b)
    assert near(row, (0.2, -0.01, 0.1)) < 0.01 and row["out_m"] == pytest.approx(0.01, abs=0.001)


HOLLOW = cut(box(0.4, 0.3, 0.2), box(0.38, 0.28, 0.2, at=(0, 0, 0.01)))


def test_a_lining_that_rests_in_a_hollow_case_is_clean():
    """It touches the floor and the sides, and it stands out of the open top."""
    for lining in (box(0.38, 0.28, 0.3, at=(0, 0, 0.06)), box(0.376, 0.276, 0.1, at=(0, 0, -0.04)),
                   cut(box(0.38, 0.28, 0.18), box(0.37, 0.27, 0.18, at=(0, 0, 0.005)))):
        assert rows(cased(lining, HOLLOW)) == []
    planks = Asset("planks")  # the same case, from five boards
    for s in (-1, 1):
        planks.part(box(0.01, 0.3, 0.2, at=(s * 0.195, 0, 0)), group="case", material="wood")
        planks.part(box(0.38, 0.01, 0.2, at=(0, s * 0.145, 0)), group="case", material="wood")
    planks.part(box(0.38, 0.28, 0.01, at=(0, 0, -0.095)), group="case", material="wood")
    planks.part(box(0.38, 0.28, 0.15, at=(0, 0, -0.015)), group="lining", material="cloth")
    planks.inside("lining", "case", fit="held")
    assert rows(planks) == []


def test_a_lining_too_big_for_a_hollow_case_shows_through_its_side():
    found = rows(cased(box(0.404, 0.2, 0.1), HOLLOW))
    assert sorted(round(r["near_m"][0], 3) for r in found) == [-0.202, 0.202]
    assert all(r["out_m"] == pytest.approx(0.002, abs=1e-4) for r in found)


def test_the_flat_ends_of_a_tube_are_openings_unless_told_otherwise():
    """An arm that ends 2 cm past its cuff, flat end and all, on the same line as the sleeve."""
    for make in (lambda r, n, **k: tube(n, r, **k), lambda r, n, **k: cylinder(r, n, **k),
                 lambda r, n, **k: tube(n, r, bend=40.0, **k),
                 lambda r, n, **k: cylinder(r, n, axis="-y", turn=(0, 0, 30), at=(0.1, 0.2, 0.3)),
                 lambda r, n, **k: revolve([(r, 0), (r, n)], axis="-x"),
                 lambda r, n, **k: revolve([(r, n), (r, 0)]),
                 lambda r, n, **k: loft([(2 * r, 2 * r)] * 3, path=[(0, 0, 0), (0, 0, n / 2), (0, 0, n)]),
                 lambda r, n, **k: sweep([(r, -r), (r, r), (-r, r), (-r, -r)], [(0, 0, 0), (n, 0, n)])):
        a = Asset("arm")
        a.part(make(0.06, 0.30), group="sleeve", material="cloth", at=(0.1, 0, 0.4), turn=(20, 30, 0))
        a.part(make(0.05, 0.30), group="arm", material="skin", at=(0.1, 0, 0.4), turn=(20, 30, 0))
        a.inside("arm", "sleeve", fit="worn")
        assert rows(a) == []
        a._inside = []
        a.inside("arm", "sleeve", fit="worn", ends="closed")
        assert len(rows(a)) == 2  # the two flat ends, in one plane


def test_a_part_beside_the_outer_one_says_nothing():
    """A hand hanging by the jacket, and the other sleeve's arm: near its outside, and inside nothing."""
    a = dressed("open mesh")
    a.part(box(0.04, 0.08, 0.16), group="hand", material="skin", at=(0.21, 0, 0.9))
    a.inside(["hand", "trousers"], "jacket", fit="worn")
    assert rows(a) == []
    assert any("did not judge" in note and "hand (part 4)" in note for note in notes(a))  # nor the legs' own rule


def test_past_the_open_edge_of_an_inner_part_there_is_nothing_to_show():
    """Trousers drawn as an open sheet end at the waist, and the jacket narrows above them."""
    points, faces = limb(0.18, 0.5, n=48)
    points[:, :2] *= np.interp(points[:, 2], [0.27, 0.30], [1, 0.16 / 0.18])[:, None]
    a = Asset("waist")
    a.part(mesh(points, faces), group="jacket", material="cloth", at=(0, 0, 0.8))
    a.part(mesh(*limb(0.165, 0.3)), group="trousers", material="cloth", at=(0, 0, 0.75))
    a.inside("trousers", "jacket", fit="worn")
    assert rows(a) == []


def test_where_two_outer_parts_overlap_the_buried_one_is_not_looked_at():
    """The end of a sleeve lies inside the jacket's body, and so does the shoulder under it."""
    a = Asset("shoulder")
    a.part(box(0.4, 0.24, 0.5), group="jacket", material="cloth")
    a.part(box(0.30, 0.12, 0.12), group="jacket", material="cloth", at=(0.25, 0, 0.1))  # from x 0.1 to 0.4
    a.part(box(0.38, 0.10, 0.10), group="body", material="skin", at=(0, 0, 0.1))
    a.inside("body", "jacket", fit="worn")
    assert rows(a) == []
    a.part(box(0.28, 0.10, 0.126), group="body", material="skin", at=(0.25, 0, 0.1))  # out of the sleeve's top
    found = rows(a)
    assert {round(r["near_m"][2], 3) for r in found} == {0.163, 0.037} and len(found) == 2, found


def test_groups_parts_and_lists_of_them():
    a = Asset("named")
    case = a.part(box(0.2, 0.2, 0.2), group="case", material="wood")
    big = a.part(box(0.22, 0.1, 0.1), group="lining", material="cloth")
    a.part(box(0.1, 0.1, 0.1), group="lining", material="cloth")
    a.part(box(0.1, 0.22, 0.1), group="other", material="cloth")
    assert a.inside(big, case, fit="set") is None
    assert {r["part"] for r in rows(a)} == {1}
    a._inside = []
    a.inside(["lining", "other"], [case], fit="set", margin=0)
    assert {r["part"] for r in rows(a)} == {1, 3}
    assert a.to_record(source="", params={})["inside"] == [
        {"inner": ["lining", "other"], "outer": [0], "fit": "set", "margin": 0.0, "ends": "open"}]


# ---- poses


def jointed(bump=0.0):
    """A trouser leg that bends under a stiff jacket skirt."""
    a = Asset("jointed")
    hips = a.bone("hips", at=(0, 0, 0.9), role="hips")
    thigh = a.bone("thigh", on=hips, at=(0, 0, -0.05), toward=(0, 0, -1), length=0.4, role="left_upper_leg")
    bumps = [(0, 0.4 * 16 / 39, bump, 0.05)] if bump else []  # clear of the joint, so it bends no skin
    a.part(mesh(*limb(0.22, 0.3)), group="jacket", material="cloth", on=hips, at=(0, 0, -0.25))
    a.part(mesh(*limb(0.1, 0.4, bumps=bumps, open_=False)), group="leg", material="cloth", on=thigh)
    a.part(box(0.2, 0.2, 0.1), group="pelvis", material="cloth", on=hips)
    a.inside(["leg", "pelvis"], "jacket", fit="worn")
    return a


def test_a_fault_in_one_pose_alone_names_the_pose():
    """The leg swings 60 degrees up through the skirt's front, and 25 degrees back."""
    found = rows(jointed())
    assert [r["pose"] for r in found] == ["thigh turned -60 degrees"], found
    (row,) = found
    # The leg's end, 0.4 m down and 0.1 m forward of the joint, turned 60 degrees: that far past the skirt.
    out = 0.4 * math.sin(math.radians(60)) + 0.1 * math.cos(math.radians(60)) - 0.22
    assert row["pose_s"] == 7.0 and row["out_m"] == pytest.approx(out, abs=0.002) and "worst" not in row
    assert row["near_posed_m"] != row["near_m"]
    # At rest the place is on the leg, below the hip; posed it is in front of the jacket.
    assert math.hypot(*row["near_m"][:2]) < 0.101 and row["near_m"][2] < 0.85
    assert math.hypot(*row["near_posed_m"][:2]) > 0.22


def test_a_fault_at_rest_is_one_row_however_many_poses_it_shows_in():
    (row,) = rows(jointed(bump=0.15))
    assert near(row, (0.25, 0, 0.85 - 0.4 * 16 / 39)) < 0.01 and row["out_m"] == pytest.approx(0.03, abs=0.002)
    assert "pose" not in row
    # The bulge is on the leg that swings through the jacket's front, all one stretch of the leg there.
    assert row["worst"]["pose"] == "thigh turned -60 degrees" and row["worst"]["out_m"] > row["out_m"]
    assert re.search(rf"stands [\d.]+ mm out at \([^)]+\) m in the asset's frame, and stands [\d.]+ mm out with thigh turned "
                     rf"-60 degrees \(second 7 of the test clip\)\. Move leg in there by 36\.\d mm", showing_message(row))


def test_a_clean_figure_with_bones_reports_nothing_at_rest_or_in_a_pose():
    """Trousers of a piece for each bone over legs that bend at the hip and the knee, and a jacket's body."""
    a = Asset("figure")
    hips = a.bone("hips", at=(0, 0, 0.95), role="hips")
    spine = a.bone("spine", on=hips, toward=(0, 0, 1), length=0.3, role="spine")
    a.part(mesh(*limb(0.15, 0.3, open_=False)), group="body", material="skin", on=spine)
    a.part(mesh(*limb(0.16, 0.28)), group="jacket", material="cloth", on=spine, at=(0, 0, 0.01))
    for s, side in ((1, "left"), (-1, "right")):
        thigh = a.bone(f"thigh_{side}", on=hips, at=(s * 0.1, 0, -0.03), toward=(0, 0, -1), length=0.42,
                       role=f"{side}_upper_leg")
        shin = a.bone(f"shin_{side}", on=thigh, length=0.42, role=f"{side}_lower_leg")
        for bone, top, foot in ((thigh, 0.08, 0.06), (shin, 0.06, 0.045)):
            for group, grow in (("leg", 0.0), ("trousers", 0.012)):
                points, faces = limb(1.0, 0.42, open_=group == "trousers")
                points[:, :2] *= np.interp(points[:, 2], [0, 0.42], [top + grow, foot + grow])[:, None]
                a.part(mesh(points, faces), group=group, material="cloth", on=bone)
    a.inside("leg", "trousers", fit="worn")
    a.inside("body", "jacket", fit="worn")
    bundle, record = drawn(a)
    assert len(inside.poses(bundle)) > 10 and inside.checked(bundle, record) == ([], [])


def test_faults_of_two_limbs_in_two_poses_are_two_rows():
    a = Asset("legs")
    hips = a.bone("hips", at=(0, 0, 0.9), role="hips")
    a.part(mesh(*limb(0.25, 0.3)), group="jacket", material="cloth", on=hips, at=(0, 0, -0.2))
    for s, side in ((1, "left"), (-1, "right")):
        thigh = a.bone(f"thigh_{side}", on=hips, at=(s * 0.07, 0, -0.05), toward=(0, 0, -1), length=0.4,
                       role=f"{side}_upper_leg")
        a.part(tube(0.4, 0.09), group="leg", material="cloth", on=thigh)  # the two overlap at the crotch
    a.inside("leg", "jacket", fit="worn")
    assert sorted(r["pose"] for r in rows(a)) == ["thigh_left turned -60 degrees", "thigh_right turned -60 degrees"]


def test_parts_that_move_as_one_are_looked_at_once(monkeypatch):
    a = Asset("rigid")
    bones = [a.bone("root", at=(0, 0, 0.5))]
    for i in range(6):
        bones.append(a.bone(f"b{i}", on=bones[-1], length=0.1))
    a.part(box(0.2, 0.1, 0.02), group="lid", material="cloth", on=bones[0], at=(0, 0, -0.2))
    a.part(box(0.2, 0.2, 0.2), group="case", material="wood", on=bones[0], at=(0, 0, -0.2))
    a.inside("lid", "case", fit="set", margin=0)
    calls = []
    plain = inside.crossing_pairs
    monkeypatch.setattr(inside, "crossing_pairs", lambda *args: calls.append(1) or plain(*args))
    assert rows(a) == [] and len(calls) == 1, len(calls)  # at rest


# ---- the search


def test_the_nearest_triangle_is_the_one_every_triangle_gives():
    from greenware.measure.surface import point_faces

    rng = np.random.default_rng(7)
    for scale in (1.0, 0.01, 30.0):
        faces = rng.normal(size=(500, 1, 3)) * scale + rng.normal(size=(500, 3, 3)) * rng.choice([0.02, 2.0], (500, 1, 1))
        spots = rng.normal(size=(300, 3)) * scale * 1.3
        tri, weights = inside.Near(faces)(spots)
        assert np.allclose(weights.sum(axis=1), 1) and (weights >= 0).all()
        got = np.linalg.norm(spots - np.einsum("ki,kij->kj", weights, faces[tri]), axis=1)
        every = np.array([math.sqrt(point_faces(p, faces).min()) for p in spots])
        assert np.allclose(got, every, atol=1e-9 * scale)


# ---- refusals, and their next steps


def test_wrong_names_are_refused_with_the_names_that_work(workspace):
    body = ("from greenware import Asset, box\n\n\ndef build(p):\n    a = Asset('named')\n"
            "    a.part(box(1, 1, 1), group='case', material='wood')\n"
            "    a.part(box(0.5, 0.5, 0.5), group='lining', material='cloth')\n    a.inside({}, fit='set')\n    return a\n")
    program = workspace / "programs" / "named.gw.py"
    for call, says in {
        "'linning', 'case'": "has no group 'linning'. Name one it has: case, lining",
        "'lining', 'lining'": "part 1 (lining) is both inner and outer. Name it on one side only",
        "'lining', ['lining', 'case']": "part 1 (lining) is both inner and outer",
        "'lining', 'case', margin=-1": "must be a finite number of metres, 0 or more, not -1",
        "'lining', 'case', margin=float('nan')": "must be a finite number of metres, 0 or more, not nan",
        "'lining', 'case', margin='2mm'": "must be a finite number of metres, 0 or more, not '2mm'",
        "'lining', 'case', ends='flat'": "is 'open' or 'closed', not 'flat'",
        "'lining', []": "inside(outer=) takes a group's name, a part's handle, or a list of them",
        "3, 'case'": "inside(inner=) takes a group's name, a part's handle, or a list of them",
        "'lining', 'case', margin=2": "the margin of 2 m round lining is more than the length of case, 1 m",
        "'lining', 'case', margin=1e308": "is more than the length of case",
        "Asset('b').part(box(1, 1, 1), group='case', material='wood'), 'case'": "works only in the asset that made it",
    }.items():
        program.write_text(body.format(call), encoding="utf-8")
        error = sdk("build", program="programs/named.gw.py")["error"]
        assert says in error["message"] and error["next"], (call, error)
    program.write_text(body.format("'lining', 'case'"), encoding="utf-8")  # the step, followed
    assert sdk("build", program="programs/named.gw.py")["warnings"] == []


def test_a_group_not_drawn_at_full_detail_and_too_many_calls_are_refused():
    a = Asset("far")
    a.part(box(1, 1, 1), group="case", material="wood")
    a.part(box(0.5, 0.5, 0.5), group="near", material="wood")
    a.part(box(0.5, 0.5, 0.5), group="stand_in", material="wood")
    a.levels(count=2, stand_in=show_from(1), near=drop(1))
    a.inside("stand_in", "case", fit="set")
    with pytest.raises(ValueError, match="stand_in is not drawn at full detail, where the check looks"):
        a.to_record(source="0" * 64, params={}) and drawn(a)
    b = Asset("many")
    for _ in range(LIMITS["inside"]):
        b.inside("x", "y", fit="held")
    with pytest.raises(ValueError, match="more than 32 times: name several groups in one call, as a list"):
        b.inside("x", "y", fit="held")


@pytest.mark.parametrize("width, margin", [(0.21, 0.002), (0.2, 0.002), (0.1975, 0.002), (0.2031, 0.0), (0.25, 0.01)])
def test_the_move_a_warning_asks_for_clears_it(width, margin):
    """The number in the message, taken from each side of the box, word for word."""
    found = rows(cased(width, margin=margin))
    moves = [float(re.search(r"Move lining in there by ([\d.]+) mm", showing_message(r)).group(1)) for r in found]
    assert len(moves) == 2
    assert rows(cased(width - sum(moves) / 1000, margin=margin)) == []


@pytest.mark.parametrize("jacket, degrees, z, out, wide", [
    ("open mesh", 5 * 360 / 64, 0.2, 0.03, 0.05), ("open mesh", 30, 0.2, 0.03, 0.05), ("tube", 31.3, 0.183, 0.055, 0.03),
    ("thick", 100, 0.1112, 0.03, 0.05), ("cylinder", 217.7, 0.131, 0.04, 0.02), ("loft", 301.9, 0.24, 0.02, 0.06)])
def test_the_move_a_warning_asks_for_clears_a_bulge(jacket, degrees, z, out, wide):
    """The first bulge's tip is at a corner of the trousers, and the others' are not."""
    (row,) = rows(dressed(jacket, bumps=[(degrees, z, out, wide)]))
    by = float(re.search(r"in there by ([\d.]+) mm", showing_message(row)).group(1)) / 1000
    assert rows(dressed(jacket, bumps=[(degrees, z, out - by, wide)])) == []


def test_what_a_warning_asks_for_in_a_pose_clears_it():
    """A wider skirt, or a skirt that follows the thigh."""
    def jacket(radius, follows="hips"):
        a = Asset("jointed")
        hips = a.bone("hips", at=(0, 0, 0.9), role="hips")
        thigh = a.bone("thigh", on=hips, at=(0, 0, -0.05), toward=(0, 0, -1), length=0.4, role="left_upper_leg")
        on, at = (hips, (0, 0, -0.25)) if follows == "hips" else (thigh, (0, 0, -0.1))  # 0.3 m down from the waist
        a.part(mesh(*limb(radius, 0.3)), group="jacket", material="cloth", on=on, at=at)
        a.part(mesh(*limb(0.1, 0.4, open_=False)), group="leg", material="cloth", on=thigh)
        a.inside("leg", "jacket", fit="worn")
        return rows(a)

    assert [r["pose"] for r in jacket(0.22)] == ["thigh turned -60 degrees"]
    assert jacket(0.45) == []
    assert jacket(0.22, "thigh") == []


def test_leaving_the_part_out_of_inside_clears_it():
    a = cased(0.21)
    assert "leave that part out of inside()" in showing_message(rows(a)[0])
    a._inside = []
    assert rows(a) == []


def test_the_words():
    through, close = rows(cased(0.21))[0], rows(cased(0.1975))[0]
    assert re.fullmatch(
        r"lining \(part 1\) shows through case \(part 0\): it stands 5 mm out at \([-\d., ]+\) m in the asset's frame\. "
        r"Move lining in there by 8\.1 mm, or case out\. If it is meant to show, leave that part out of inside\(\)",
        showing_message(through)), showing_message(through)
    assert "is too close to case (part 0): 1.25 mm inside it, with a margin of 2 mm at (" in showing_message(close)
    (posed,) = rows(jointed())
    assert re.search(r"it stands [\d.]+ mm out with thigh turned -60 degrees \(second 7 of the test clip\), at the place "
                     r"that at rest is \([-\d., ]+\) m in the asset's frame\. To use that pose, make jacket wider there, or "
                     r"have it follow the bones leg does\. If the pose is never used, or it is meant to show, leave that "
                     r"part out of inside\(\)$", showing_message(posed)), showing_message(posed)


# ---- what it costs to say nothing, and the size of what it says


def test_an_asset_that_says_nothing_costs_nothing_and_keeps_its_bytes(monkeypatch):
    def made(say):
        a = Asset("plain")
        a.part(box(0.2, 0.2, 0.2), group="case", material="wood")
        a.part(box(0.1, 0.1, 0.1), group="lining", material="cloth")
        if say:
            a.inside("lining", "case", fit="set")
        record = PartsRecord.model_validate(a.to_record(source="0" * 64, params={}))
        return record, make_bundle(record, [draw_level(record, 0)], "x")

    record, quiet = made(False)
    said, loud = made(True)
    assert "inside" not in record.model_dump(mode="json", exclude_none=True)
    assert b"inside" not in quiet["files"]["plain.parts.json"]
    # Saying it changes the parts record alone: the GLB is the same but for the sidecar's hash it points at.
    assert quiet["glb_levels"][0][0].positions.tobytes() == loud["glb_levels"][0][0].positions.tobytes()
    for key in ("fingerprint", "output_id"):
        assert quiet["sidecar"][key] == loud["sidecar"][key]
    monkeypatch.setattr(inside, "body", lambda *a: pytest.fail("an asset that says nothing was looked at"))
    bundle, record = drawn(plain_asset())
    assert inside.checked(bundle, record) == ([], [])


def plain_asset():
    a = Asset("plain")
    a.part(box(0.2, 0.2, 0.2), group="case", material="wood")
    return a


def test_parts_too_large_to_check_get_a_note(monkeypatch):
    monkeypatch.setattr(inside, "MOST", 100)
    found, (note,) = inside.checked(*drawn(jointed(bump=0.15)))  # too many triangles times poses: rest alone
    assert len(found) == 1 and "worst" not in found[0]
    assert "triangles in all, too many to check in the 5 poses of the test clip, so it checked them at rest only" in note
    monkeypatch.setattr(inside, "MOST_AT_REST", 10)
    found, (note,) = inside.checked(*drawn(dressed("open mesh", bumps=[(30, 0.2, 0.03, 0.05)])))
    assert found == [] and "too many to check: it takes 10 at most" in note


def test_the_limit_is_over_all_the_rules(monkeypatch):
    a = jointed()
    bundle, record = drawn(a)
    _, notes = inside.checked(bundle, record)
    assert notes == []
    count = sum(len(prim.indices) for prim, _, _ in bundle.at_rest(0))
    monkeypatch.setattr(inside, "MOST", count * 7)
    assert inside.checked(bundle, record)[1] == []
    a.inside("pelvis", "jacket", fit="worn")
    assert "at rest only" in inside.checked(*drawn(a))[1][0]


# ---- through the build and the measure

JACKET = '''import math

import numpy as np
from greenware import Asset, box, mesh, slide, tube

PARAMS = {"bump": 0.03, "count": 1, "slides": 0, "rings": 1}


def limb(radius, length, bumps=(), n=48, m=40):
    angle, up = np.meshgrid(np.linspace(0, 2 * np.pi, n, endpoint=False), np.linspace(0, length, m))
    r = np.full(angle.shape, radius)
    for degrees, z, out in bumps:
        turn = np.angle(np.exp(1j * (angle - math.radians(degrees)))) * radius
        r += out * np.exp(-(turn ** 2 + (up - z) ** 2) / 0.03 ** 2)
    points = np.stack([r * np.cos(angle), r * np.sin(angle), up], axis=2).reshape(-1, 3)
    faces = [t for j in range(m - 1) for i in range(n)
             for a, b, c, d in [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i)]
             for t in [(a, b, c), (a, c, d)]]
    return mesh(points, np.array(faces))


def build(p):
    a = Asset("jacket")
    bumps = [(30 + 360 * i / p.count, 0.08 + 0.1 * (i % 2), p.bump) for i in range(p.count)]
    a.part(limb(0.18, 0.5), group="jacket", material="cloth", at=(0, 0, 0.8))
    for k in range(int(p.rings)):
        a.part(limb(0.165, 0.3, bumps), group="trousers", material="cloth", at=(0, 0, 0.75),
               **({"turn": (0, 0, 7 * k)} if k else {}))
    for side in (-1, 1):
        a.part(tube(0.85, (0.06, 0.08)), group="trousers", material="cloth", at=(side * 0.08, 0, 0))
    a.inside("trousers", "jacket", fit="worn")
    if p.slides:
        a.part(box(0.05, 0.05, 0.05), group="phone", material="cloth", at=(0, 0, 1.2), moves=slide("z", (0, 0.1)))
        a.inside("phone", "jacket", fit="held")
    return a
'''


@pytest.fixture
def jacket(workspace):
    (workspace / "programs" / "jacket.gw.py").write_text(JACKET, encoding="utf-8")
    return "programs/jacket.gw.py"


def test_a_jacket_over_trousers_on_all_three_routes(jacket):
    built = every_route("build", program=jacket)
    (row,) = built["measures"]["shows_through"]
    apex = (0.195 * math.cos(math.radians(30)), 0.195 * math.sin(math.radians(30)), 0.83)
    assert near(row, apex) < 0.01 and row["out_m"] == pytest.approx(0.015, abs=0.002)
    assert built["warnings"] == [showing_message(row)]
    for detail in ("summary", "full"):
        measured = every_route("measure", bundle="out/jacket", detail=detail)
        assert measured["shows_through"] == [row]
    import greenware

    text = greenware.measure("out/jacket").text()
    assert f"warning: {showing_message(row)}" in text.splitlines()
    # The fault put right: nothing is said, and the record still holds the rule, which check rebuilds from.
    clean = sdk("build", program=jacket, params={"bump": 0.0})
    assert clean["warnings"] == [] and "shows_through" not in clean["measures"]
    assert json.loads(Path("out/jacket/jacket.parts.json").read_text(encoding="utf-8"))["inside"] == [
        {"inner": ["trousers"], "outer": ["jacket"], "fit": "worn", "margin": 0.002, "ends": "open"}]
    assert sdk("check", bundle="out/jacket")["ok"]


def test_many_faults_keep_the_report_inside_its_size(jacket):
    from greenware.measure.report import REPORT_CHARS

    built = sdk("build", program=jacket, params={"count": 14, "bump": 0.03, "slides": 1, "rings": 6})
    measures = built["measures"]
    shown, left = measures["shows_through"], measures["shows_through_not_shown"]
    full = sdk("measure", bundle="out/jacket", detail="full")
    assert len(shown) + left == len(full["shows_through"]) >= 14 and left > 0 and shown
    assert shown == full["shows_through"][:len(shown)]
    assert len(json.dumps(built, separators=(",", ":"))) <= REPORT_CHARS
    through = [w for w in built["warnings"] if "through" in w]
    assert len(through) == len(shown) + 1 and through[-1].startswith(f"and {left} more places where a part shows")
    assert 'measure(bundle, detail="full")' in through[-1]
    assert full["size"]["rows"] >= len(full["shows_through"])
    # What was not checked is never cut, and counts as no fault.
    (note,) = measures["inside_not_checked"]
    assert full["inside_not_checked"] == [note] and note not in built["warnings"]
    import greenware

    lines = greenware.measure("out/jacket").text().splitlines()
    assert lines.index(f"note: {note}") < lines.index(f"warning: {showing_message(shown[0])}")


def test_the_build_checks_the_poses_too(workspace):
    """The build's bundle is in memory and the measure's is read from disk: both must find the clip."""
    program = workspace / "programs" / "skirt.gw.py"
    program.write_text(
        "from greenware import Asset, box, tube\n\n\ndef build(p):\n    a = Asset('skirt')\n"
        "    hips = a.bone('hips', at=(0, 0, 0.9), role='hips')\n"
        "    thigh = a.bone('thigh', on=hips, at=(0, 0, -0.05), toward=(0, 0, -1), length=0.4, "
        "role='left_upper_leg')\n"
        "    a.part(tube(0.3, 0.22), group='jacket', material='cloth', on=hips, at=(0, 0, -0.25))\n"
        "    a.part(tube(0.4, 0.1), group='leg', material='cloth', on=thigh)\n"
        "    a.inside('leg', 'jacket', fit='worn')\n    return a\n", encoding="utf-8")
    built = sdk("build", program="programs/skirt.gw.py")
    (row,) = built["measures"]["shows_through"]
    assert row["pose"] == "thigh turned -60 degrees"
    assert sum("with thigh turned -60 degrees" in w for w in built["warnings"]) == 1
    assert sdk("measure", bundle="out/skirt")["shows_through"] == [row]
    checked = sdk("check", bundle="out/skirt")  # a warning refuses nothing
    assert checked["ok"] and checked["integrity"] == "match"


def test_hinges_and_slides_are_checked_where_they_rest(workspace):
    program = workspace / "programs" / "drawer.gw.py"
    program.write_text(
        "from greenware import Asset, box, cut, slide\n\nPARAMS = {'width': 0.36}\n\n\ndef build(p):\n    a = Asset('drawer')\n"
        "    case = a.part(cut(box(0.4, 0.4, 0.2), box(0.38, 0.4, 0.18, at=(0, -0.01, 0))), group='case', "
        "material='wood')\n"
        "    a.part(box(p.width, 0.36, 0.16), group='tray', material='wood', on=case, moves=slide('y', (-0.3, 0)))\n"
        "    a.inside('tray', 'case', fit='held')\n    return a\n", encoding="utf-8")
    built = sdk("build", program="programs/drawer.gw.py")
    assert built["warnings"] == []
    assert built["measures"]["inside_not_checked"] == [
        "inside() checked tray (part 1) only where the hinges and slides rest. To check another place, build the asset "
        "once with it as the rest"]
    warned = sdk("build", program="programs/drawer.gw.py", params={"width": 0.41})["warnings"]
    assert len(warned) == 2 and all("tray (part 1) shows through case (part 0)" in w for w in warned)
