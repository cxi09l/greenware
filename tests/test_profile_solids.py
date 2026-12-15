"""M1-02: round parts, sweeps and revolved profiles.

Each family is checked against an expectation worked out here, not by the drawer: the surface is closed and
wound outward, its size is the size asked for, and its volume matches the analytic or polyhedral value."""
from __future__ import annotations

import math
import shutil
from pathlib import Path

import numpy as np
import pytest

from greenware import capsule, ellipsoid, revolve, sphere, sweep
from greenware.draw.kinds import draw_shape


def closed(mesh) -> bool:
    """Every edge, corners joined by position, is used once each way: closed and consistently wound."""
    _, ids = np.unique(np.asarray(mesh.positions, np.float32), axis=0, return_inverse=True)
    t = ids.ravel()[np.asarray(mesh.indices, int)]
    edges = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    forward = {tuple(e) for e in edges}
    return len(forward) == len(edges) and all((b, a) in forward for a, b in forward)


def volume(mesh) -> float:
    p, t = mesh.positions, mesh.indices.astype(int)
    return float(np.einsum("ij,ij->i", p[t[:, 0]], np.cross(p[t[:, 1]], p[t[:, 2]])).sum() / 6)


def faces_out(mesh) -> bool:
    """Each of every triangle's three corner normals leans the way its winding faces, and every normal has unit
    length. (Summing a triangle's corners would let one corner point inward beside two that point out.)"""
    p, t = mesh.positions, mesh.indices.astype(int)
    face = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
    agree = np.einsum("ij,ikj->ik", face, mesh.normals[t]) > 0
    return bool(np.all(agree) and np.allclose(np.linalg.norm(mesh.normals, axis=1), 1.0))


def no_slivers(mesh) -> bool:
    p, t = mesh.positions, mesh.indices.astype(int)
    area = np.linalg.norm(np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]), axis=1) / 2
    return bool(np.all(area > 1e-12))


def solid(shape):
    mesh = draw_shape(shape.to_record())
    assert closed(mesh), "the surface is not closed"
    assert faces_out(mesh), "a triangle faces inward"
    assert no_slivers(mesh), "a triangle has no area"
    return mesh


def polygon(n: int, r: float) -> list[tuple[float, float]]:
    return [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def polygon_area(n: int, r: float) -> float:
    return n / 2 * r * r * math.sin(2 * math.pi / n)


# Spheres and ellipsoids ----------------------------------------------------------------------------------

@pytest.mark.parametrize("radii", [(0.1, 0.1, 0.1), (0.3, 0.2, 0.05)])
def test_ellipsoid_is_closed_and_reaches_each_half_axis(radii):
    shape = sphere(radii[0], rings=16, segments=32) if len(set(radii)) == 1 else ellipsoid(*radii, rings=16,
                                                                                          segments=32)
    mesh = solid(shape)
    assert np.allclose(mesh.positions.max(axis=0), radii, atol=1e-9)
    assert np.allclose(mesh.positions.min(axis=0), [-r for r in radii], atol=1e-9)
    exact = 4 / 3 * math.pi * radii[0] * radii[1] * radii[2]
    coarse = abs(volume(mesh) - exact) / exact
    fine = abs(volume(solid(ellipsoid(*radii, rings=32, segments=64))) - exact) / exact
    assert coarse < 0.03 and fine < coarse / 2


def test_sphere_normals_point_away_from_its_centre():
    mesh = solid(sphere(0.25, at=(1, 2, 3)))
    away = mesh.positions - np.array([1, 2, 3])
    assert np.all(np.einsum("ij,ij->i", away, mesh.normals) > 0)


# Capsules ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("axis", ["+x", "-x", "+y", "-y", "+z", "-z"])
def test_capsule_runs_its_whole_length_along_its_axis(axis):
    r, length = 0.05, 0.3
    mesh = solid(capsule(r, length, axis=axis, sides=32, rings=8))
    i, sign = "xyz".index(axis[1]), (1 if axis[0] == "+" else -1)
    along = mesh.positions[:, i] * sign
    assert along.min() == pytest.approx(0, abs=1e-9) and along.max() == pytest.approx(length, abs=1e-9)
    across = np.delete(mesh.positions, i, axis=1)
    assert np.linalg.norm(across, axis=1).max() == pytest.approx(r, abs=1e-9)
    exact = math.pi * r * r * (length - 2 * r) + 4 / 3 * math.pi * r ** 3
    assert volume(mesh) == pytest.approx(exact, rel=0.03)


def test_capsule_shorter_than_its_diameter_is_refused():
    with pytest.raises(ValueError, match="2 \\* radius"):
        capsule(0.1, 0.15)


# Sweeps --------------------------------------------------------------------------------------------------

def test_straight_sweep_is_an_exact_prism():
    mesh = solid(sweep((0.2, 0.1), [(0, 0, 0), (0, 0, 1.5)]))
    assert volume(mesh) == pytest.approx(0.2 * 0.1 * 1.5, rel=1e-9)
    assert mesh.positions[:, 2].min() == pytest.approx(0) and mesh.positions[:, 2].max() == pytest.approx(1.5)


def test_scaled_sweep_is_an_exact_frustum():
    mesh = solid(sweep((0.2, 0.2), [(0, 0, 0), (0, 0, 0.6)], scale=[1.0, 0.5]))
    a1, a2 = 0.04, 0.01
    assert volume(mesh) == pytest.approx(0.6 / 3 * (a1 + a2 + math.sqrt(a1 * a2)), rel=1e-9)


def test_twisted_open_sweep_turns_its_end_section():
    path = [(0, 0, z) for z in np.linspace(0, 1, 49)]
    mesh = solid(sweep((0.1, 0.1), path, twist=90))
    assert volume(mesh) == pytest.approx(0.01, rel=0.01)
    top = mesh.positions[np.isclose(mesh.positions[:, 2], 1.0)][:, :2]
    corners = {tuple(np.round(c, 9)) for c in top}
    square = {(0.05, 0.05), (-0.05, 0.05), (-0.05, -0.05), (0.05, -0.05)}
    assert corners == square  # a quarter turn brings a square onto itself


def test_bent_sweep_keeps_the_volume_pappus_gives():
    n, r, bend = 16, 0.02, 0.5
    arc = [(bend * math.cos(a), bend * math.sin(a), 0.0) for a in np.linspace(0, math.pi / 2, 65)]
    mesh = solid(sweep(polygon(n, r), arc))
    assert volume(mesh) == pytest.approx(polygon_area(n, r) * bend * math.pi / 2, rel=0.01)


def test_closed_loop_sweep_has_no_caps_and_no_seam():
    n, r, ring = 16, 0.05, 0.4
    loop = [(ring * math.cos(a), ring * math.sin(a), 0.0) for a in np.linspace(0, 2 * math.pi, 64, endpoint=False)]
    mesh = solid(sweep(polygon(n, r), loop, closed=True))
    assert volume(mesh) == pytest.approx(polygon_area(n, r) * 2 * math.pi * ring, rel=0.01)


def test_closed_sweep_along_a_knot_closes_with_an_uneven_section():
    t = np.linspace(0, 2 * math.pi, 240, endpoint=False)
    knot = np.column_stack([np.sin(t) + 2 * np.sin(2 * t), np.cos(t) - 2 * np.cos(2 * t), -np.sin(3 * t)]) * 0.1
    mesh = solid(sweep((0.03, 0.012), knot, closed=True))  # the frames do not return to themselves on a knot
    # A thin section along a gently bending path: the section's area times the path's length (Pappus).
    length = float(np.linalg.norm(np.roll(knot, -1, axis=0) - knot, axis=1).sum())
    assert volume(mesh) == pytest.approx(0.03 * 0.012 * length, rel=0.005)


def test_a_sweep_corner_is_mitred_so_the_bar_keeps_its_width():
    mesh = solid(sweep((0.1, 0.1), [(0, 0, 0), (1, 0, 0), (1, 1, 0)]))
    assert volume(mesh) == pytest.approx(0.1 * 0.1 * 2.0, rel=1e-9)  # an L of two mitred 1 m arms
    # The corner's section lies on the mitre line x + y = 1, from the inside corner (0.95, 0.05) to the outside
    # corner (1.05, -0.05): unmitred, it would reach only 0.0354 either side of the path.
    corner = mesh.positions[np.isclose(mesh.positions[:, 0] + mesh.positions[:, 1], 1.0, atol=1e-9)]
    assert corner[:, 0].min() == pytest.approx(0.95, abs=1e-9) and corner[:, 0].max() == pytest.approx(1.05, abs=1e-9)
    first = mesh.positions[mesh.positions[:, 0] < 0.5]  # away from the corner the bar is 0.1 wide
    assert np.ptp(first[:, 1]) == pytest.approx(0.1, abs=1e-9)


@pytest.mark.parametrize("path, outline", [
    ([(0.08 * math.cos(a), 0.08 * math.sin(a), 0.0) for a in np.linspace(0, math.pi, 33)], (0.2, 0.05)),
    ([(0, 0, 0), (1, 0, 0), (0, 0.01, 0)], (0.1, 0.1)),  # a hairpin
    ([(0, 0, 0), (1, 0, 0), (1 - 1e-7, 1e-9, 0), (2, 0.0, 0)], (0.1, 0.1)),  # a kink 0.1 um long
])
def test_a_sweep_that_would_fold_onto_itself_is_refused(path, outline):
    with pytest.raises(ValueError, match="fold|straight back"):
        draw_shape(sweep(outline, path).to_record())


@pytest.mark.parametrize("points", [2, 3])
def test_a_twist_is_followed_however_few_path_points_carry_it(points):
    # The twist is stepped as finely as a round part's sides, so the faces stay within 0.5 mm of the twisted
    # surface: about 1% of this small bar's volume at most. Two points alone would draw a ruled solid (2/3 of
    # it at a quarter turn) or, at a whole turn, no twist at all.
    path = [(0, 0, z) for z in np.linspace(0, 1, points)]
    mesh = solid(sweep((0.1, 0.1), path, twist=90))
    assert volume(mesh) == pytest.approx(0.01, rel=0.012)
    whole = solid(sweep((0.1, 0.1), [(0, 0, 0), (0, 0, 1)], twist=360))
    assert volume(whole) == pytest.approx(0.01, rel=0.012)
    inside = whole.positions[(whole.positions[:, 2] > 1e-6) & (whole.positions[:, 2] < 1 - 1e-6)][:, :2]
    assert (np.abs(np.abs(inside) - 0.05).max(axis=1) > 0.005).any(), "no section along the way is turned"


def test_a_hexagon_typed_to_four_decimals_still_closes_a_sixth_turn():
    hexagon = [(round(0.06 * math.cos(math.pi * i / 3), 4), round(0.06 * math.sin(math.pi * i / 3), 4))
               for i in range(6)]
    loop = [(0.5 * math.cos(a), 0.5 * math.sin(a), 0.0) for a in np.linspace(0, 2 * math.pi, 96, endpoint=False)]
    solid(sweep(hexagon, loop, twist=60, closed=True))


@pytest.mark.parametrize("sides, twist", [(4, 90), (4, 360), (6, 120), (6, -60), (5, 72)])
def test_closed_sweep_twist_that_brings_the_section_back_onto_itself_closes(sides, twist):
    loop = [(0.5 * math.cos(a), 0.5 * math.sin(a), 0.0) for a in np.linspace(0, 2 * math.pi, 96, endpoint=False)]
    mesh = solid(sweep(polygon(sides, 0.06), loop, twist=twist, closed=True))
    assert volume(mesh) == pytest.approx(polygon_area(sides, 0.06) * math.pi, rel=0.02)


@pytest.mark.parametrize("sides, twist", [(4, 45), (6, 90), (5, 180)])
def test_closed_sweep_twist_that_cannot_close_is_refused(sides, twist):
    loop = [(0.5 * math.cos(a), 0.5 * math.sin(a), 0.0) for a in np.linspace(0, 2 * math.pi, 96, endpoint=False)]
    with pytest.raises(ValueError, match="onto itself"):
        draw_shape(sweep(polygon(sides, 0.06), loop, twist=twist, closed=True).to_record())


@pytest.mark.parametrize("path, closed_loop", [([(0, 0, 0)], False), ([(0, 0, 0), (1, 0, 0)], True),
                                               ([(0, 0, 0), (0, 0, 0)], False)])
def test_sweep_refuses_a_path_it_cannot_follow(path, closed_loop):
    with pytest.raises(ValueError):
        draw_shape(sweep((0.1, 0.1), path, closed=closed_loop).to_record())


# Revolved profiles ---------------------------------------------------------------------------------------

def test_revolved_rectangle_with_poles_is_an_exact_prism_of_its_polygon():
    sides, r, h = 32, 0.1, 0.3
    mesh = solid(revolve([(0, 0), (r, 0), (r, h), (0, h)], sides=sides))
    assert volume(mesh) == pytest.approx(polygon_area(sides, r) * h, rel=1e-9)
    assert mesh.positions[:, 2].min() == pytest.approx(0) and mesh.positions[:, 2].max() == pytest.approx(h)


def test_partial_revolve_caps_its_cut_faces():
    sides, r, h = 32, 0.1, 0.3
    quarter = solid(revolve([(0, 0), (r, 0), (r, h), (0, h)], angle=90, sides=sides))
    assert volume(quarter) == pytest.approx(polygon_area(sides, r) * h / 4, rel=1e-9)


def test_open_profile_away_from_the_axis_is_capped_when_whole():
    sides, profile = 48, [(0.05, 0.0), (0.10, 0.10), (0.05, 0.20)]
    mesh = solid(revolve(profile, sides=sides))
    # Capped at both ends, each profile segment turns into a frustum of regular polygons: h/3 (A1 + A2 + sqrt(A1 A2)).
    k = polygon_area(sides, 1.0)
    exact = sum(k * (b[1] - a[1]) / 3 * (a[0] ** 2 + a[0] * b[0] + b[0] ** 2) for a, b in zip(profile, profile[1:]))
    assert volume(mesh) == pytest.approx(exact, rel=1e-9)


@pytest.mark.parametrize("axis", ["+x", "-y", "+z"])
def test_revolve_turns_about_the_axis_it_names(axis):
    mesh = solid(revolve([(0, 0), (0.1, 0), (0.1, 0.4), (0, 0.4)], axis=axis, sides=16))
    i, sign = "xyz".index(axis[1]), (1 if axis[0] == "+" else -1)
    along = mesh.positions[:, i] * sign
    assert along.min() == pytest.approx(0) and along.max() == pytest.approx(0.4)


@pytest.mark.parametrize("profile, angle", [([(-0.1, 0), (0.1, 1)], 360), ([(0, 0), (0, 1)], 360),
                                            ([(0, 0), (0.1, 1)], 0), ([(0, 0), (0.1, 1)], 400)])
def test_revolve_refuses_what_it_cannot_turn(profile, angle):
    with pytest.raises(ValueError):
        revolve(profile, angle=angle)


@pytest.mark.parametrize("profile", [
    [(0, 0), (0.1, 0.25), (0, 0.5), (0.1, 0.75), (0, 1)],  # two lobes meeting on the axis
    [(0.1, 0), (0, 0.5), (0.1, 1)],  # an hourglass, pinched to a point on the axis
    [(0.1, 0), (0, 0.2), (0, 0.4), (0.1, 0.6)],  # a profile that runs along the axis for a while
])
def test_a_part_turn_of_a_profile_that_touches_the_axis_is_a_share_of_the_whole_turn(profile):
    whole = solid(revolve(profile, sides=32))
    quarter = solid(revolve(profile, angle=90, sides=32))  # 8 of the whole turn's 32 sectors
    assert volume(quarter) == pytest.approx(volume(whole) / 4, rel=1e-9)


def test_an_open_profile_with_both_ends_at_one_height_off_the_axis_turns_into_a_ring():
    profile = [(0.1, 0), (0.2, 0.1), (0.3, 0)]
    ring = solid(revolve(profile, sides=32))
    assert np.linalg.norm(ring.positions[:, :2], axis=1).min() == pytest.approx(0.1)  # nothing films the hole
    closed_profile = solid(revolve(profile + [profile[0]], sides=32))
    assert volume(ring) == pytest.approx(volume(closed_profile), rel=1e-12)
    half = solid(revolve(profile, angle=180, sides=32))
    assert volume(half) == pytest.approx(volume(ring) / 2, rel=1e-9)


@pytest.mark.parametrize("angle", [360, 90])
def test_a_profile_that_crosses_itself_when_closed_through_the_axis_is_refused(angle):
    # Closed through the axis at its ends, (0.3, 0.05) -> (0, 0.05) crosses (0.1, 0) -> (0.2, 0.1).
    with pytest.raises(ValueError, match="crosses itself"):
        draw_shape(revolve([(0.1, 0), (0.2, 0.1), (0.3, 0.05)], angle=angle).to_record())


def test_a_part_turn_never_spaces_its_sides_wider_than_the_whole_turn():
    from greenware.draw.kinds import sides_for

    r, angle = 1.0, 5.364
    mesh = solid(revolve([(0, 0), (r, 0), (r, 0.1), (0, 0.1)], angle=angle))
    at_rim = mesh.positions[np.isclose(np.linalg.norm(mesh.positions[:, :2], axis=1), r)]
    turns = np.unique(np.round(np.degrees(np.arctan2(at_rim[:, 1], at_rim[:, 0])), 9))
    assert np.diff(turns).max() <= 360 / sides_for(r) + 1e-9


# Round parts and sweeps are bounded like any part ---------------------------------------------------------

@pytest.mark.parametrize("make", [
    lambda: sweep(polygon(4096, 0.1), [(0, 0, z) for z in np.linspace(0, 1, 4096)]),
    lambda: sphere(1.0, rings=1024, segments=1024),
    lambda: revolve([(0.1 + 0.01 * math.sin(i), i / 100) for i in range(4096)], sides=1024),
    lambda: capsule(0.1, 1.0, sides=1024, rings=1024),
])
def test_a_part_too_big_to_draw_is_refused_by_the_author_function_and_the_record(make):
    from greenware.record.limits import LIMITS
    from greenware.record.schema import ShapeRecord

    cap = f"{LIMITS['part_triangles']:,}"
    with pytest.raises(ValueError, match=cap):
        make()
    with pytest.raises(ValueError, match=cap):
        ShapeRecord.model_validate(_record_of(make))


def _record_of(make):
    """The record the author function would write, made without its own check."""
    from unittest import mock

    with mock.patch("greenware.draw.curved.triangles", return_value=0):
        return make().to_record()


def test_a_capsule_barely_longer_than_its_diameter_has_no_shaft_of_slivers():
    solid(capsule(0.1, 0.2 + 1e-10, sides=32))


@pytest.mark.parametrize("level", [1, 2, 3])
@pytest.mark.parametrize("make", [
    lambda: sphere(0.3), lambda: capsule(0.05, 0.4), lambda: revolve([(0, 0), (0.2, 0.1), (0.1, 0.4), (0, 0.4)]),
    lambda: revolve([(0.1, 0), (0.2, 0.1), (0.3, 0)], angle=120),
    lambda: sweep(polygon(12, 0.05), [(0, 0, 0), (0, 0, 1)], twist=180),
])
def test_far_levels_stay_closed_and_face_out(make, level):
    whole = draw_shape(make().to_record(), level=0)
    far = draw_shape(make().to_record(), level=level)
    assert closed(far) and faces_out(far) and no_slivers(far)
    assert len(far.indices) <= len(whole.indices)


def test_the_half_millimetre_warning_covers_round_parts_and_part_turns(tmp_path):
    from helpers.three_ways import sdk

    program = tmp_path / "wide.gw.py"
    program.write_text("from greenware import Asset, capsule, revolve, sphere\n\n\ndef build(p):\n"
                       "    a = Asset('wide')\n"
                       "    a.part(sphere(7.0), group='dome', material='stone')\n"
                       "    a.part(revolve([(0, 0), (7.0, 0), (7.0, 0.2), (0, 0.2)], angle=40), group='slice',"
                       " material='stone', at=(20, 0, 0))\n"
                       "    a.part(capsule(0.1, 0.5), group='small', material='stone', at=(-20, 0, 0))\n"
                       "    return a\n", encoding="utf-8")
    report = sdk("build", program=str(program), out=str(tmp_path / "out"))
    warned = " ".join(report["warnings"])
    assert "dome:" in warned and "slice:" in warned and "small:" not in warned


# Round parts behave like any part ------------------------------------------------------------------------

ROUND_PARTS = '''
from greenware import Asset, box, capsule, hinge, revolve, sphere, sweep

PARAMS = {}


def build(p):
    a = Asset("round_parts")
    base = a.part(box(0.4, 0.4, 0.05), group="base", material="wood")
    a.part(revolve([(0, 0), (0.08, 0), (0.05, 0.2), (0, 0.2)], sides=24), group="post", material="metal",
           on=base, at=(0, 0, 0.025))
    arm = a.part(capsule(0.02, 0.3, axis="+x", sides=16), group="arm", material="metal", on=base,
                 at=(0, 0, 0.25), moves=hinge("z", angle=(-45, 45)))
    a.part(sphere(0.04, rings=8, segments=16), group="knob", material="metal", on=arm, at=(0.3, 0, 0))
    a.part(sweep((0.01, 0.01), [(0, 0, 0), (0.1, 0, 0.05), (0.2, 0, 0)]), group="rail", material="wood",
           on=base, at=(-0.1, 0.15, 0.025))
    return a
'''


CART = Path(__file__).resolve().parent / "fixtures" / "round" / "cart.gw.py"


def test_the_cart_builds_alike_three_ways(workspace):
    from greenware.bundle.read import read_bundle
    from helpers.three_ways import three_ways

    shutil.copy2(CART, workspace / "programs")
    r = three_ways("build", program="programs/cart.gw.py")
    record = (workspace / r["bundle"] / "cart.parts.json").read_text(encoding="utf-8")
    for kind in ("sphere", "capsule", "revolve", "sweep"):
        assert f'"kind": "{kind}"' in record, kind
    prims = read_bundle(workspace / r["bundle"]).levels[0][1]
    assert sorted(p.material for p in prims) == ["metal", "plaster", "rubber", "rubber", "wood"]
    for prim in prims:
        assert closed(prim), prim.material
    wheel = 32 / 2 * math.sin(2 * math.pi / 32) * (0.10 ** 2 - 0.06 ** 2) * 0.04
    for prim in (p for p in prims if p.material == "rubber"):  # each wheel in its own moving node
        assert volume(prim) == pytest.approx(wheel, rel=1e-5)


def test_round_parts_place_hang_and_move_like_other_parts(tmp_path):
    from helpers.three_ways import sdk

    program = tmp_path / "round_parts.gw.py"
    program.write_text(ROUND_PARTS, encoding="utf-8")
    report = sdk("build", program=str(program), out=str(tmp_path / "out"))
    assert "error" not in report, report
    assert report["levels"][0]["triangles"] > 0
