"""Placement uses the exported triangles, including their shared diagonal and interior peaks."""
import math

import numpy as np
import pytest

from greenware import Scene, terrain
from greenware.record.scene import ScenePlan


def test_using_the_ground_keeps_geometry_helpers_available():
    from greenware import geom

    assert geom is not terrain and callable(geom.arc)


def test_water_meets_the_real_shore_and_respects_the_bounds_even_with_a_flat_waterline():
    ground = terrain.Ground([[0, 1, 2], [0, 1, 2], [0, 1, 2]])
    ground = ground.pool((.25, .3, 1.9, 1.5), level=1.25).pool((1, 0, 2, 2), level=1)
    lake = ground.water_mesh(color=lambda depth: (depth, 0., 0.))
    pos, triangles, colors = (lake._binary[k][0] for k in ("positions", "indices", "colors"))
    assert len(np.unique(pos, axis=0)) == len(pos)
    assert np.ptp(pos[:, 0]) == 1.
    assert pos[:, 2] == pytest.approx(1.25)
    assert colors[:, 0] == pytest.approx(1.25 - pos[:, 0])
    a, b, c = pos[triangles].transpose(1, 0, 2)
    areas = np.cross(b - a, c - a)[:, 2] * .5
    assert np.min(areas) > 0
    assert np.sum(areas) == pytest.approx(1.2)
    with pytest.raises(ValueError, match="dry"):
        ground.water_mesh(1)
    with pytest.raises(ValueError, match="pool"):
        ground.water_mesh(-1)
    diagonal = terrain.Ground([[0, 2], [2, 0]]).pool((0, 0, 1, 1), level=1).water_mesh()
    a, b, c = (diagonal._binary["positions"][0][diagonal._binary["indices"][0]]).transpose(1, 0, 2)
    assert np.cross(b - a, c - a)[:, 2].sum() == pytest.approx(1.5)


def test_a_terrain_skirt_meets_every_edge_and_faces_out():
    g = terrain.Ground([[1, 2, 1], [2, 1, 2], [0, 1, 0]])
    shape = g.skirt(bottom=-1.)
    verts, indices = (shape._binary[k][0] for k in ("positions", "indices"))
    top = verts[verts[:, 2] != -1]
    assert len(np.unique(top, axis=0)) == 8
    assert all(g.at(x, y).z == z for x, y, z in top)
    a, b, c = verts[indices].transpose(1, 0, 2)
    assert (np.sum(np.cross(b-a, c-a) * (a - [1, 1, 0]), axis=1) > 0).all()
    with pytest.raises(ValueError, match="below"):
        g.skirt(bottom=0)


def test_height_and_normal_follow_the_exported_diagonal_instead_of_bilinear_interpolation():
    ground = terrain.Ground([[0, 0], [0, 2]], cell=(2, 1), origin=(-1, -2))
    a, b = ground.points([(0.5, -1.75), (-0.5, -1.25)])
    assert a.z == b.z == .5
    assert a.normal == pytest.approx((0, -2 / math.sqrt(5), 1 / math.sqrt(5)))
    assert b.normal == pytest.approx((-1 / math.sqrt(2), 0, 1 / math.sqrt(2)))
    assert ground.at(0, -1.5).z == 1.
    assert ground.at(1, -1).z == 2.
    with pytest.raises(ValueError, match="outside"):
        ground.at(1.01, -1)
    route = ground.route([(-1, -1), (1, -2)], spacing=5)
    assert [p.z for p in route] == pytest.approx([0., 1., 0.])


def test_decimal_corners_and_quarter_turns_fit_and_the_stations_include_a_crossing_within_a_cell():
    decimal = terrain.Ground([[0, 1], [0, 1]], origin=(.1, .1), cell=.2)
    assert decimal.at(.1, .1).z == 0
    tile = terrain.Ground(np.ones((5, 5)))
    assert tile.support((2., 2.), (2., 2.), turn=-1e-15).gap == 0.
    pad = tile.pad((2., 1.), (2., 4.), turn=90., height=.5)
    assert pad.support((2., 1.), (2., 4.), turn=-270.).low == .5
    ramp = terrain.Ground([[0, 1], [0, 1]]).pool((0, 0, 1, 1), level=.5)
    route = ramp.route([(0, .1), (1, .1)], spacing=10)
    assert [p.at[0] for p in route] == pytest.approx([0, .1, .5, 1.])
    assert [p.depth for p in route] == pytest.approx([.5, .4, 0., 0.])


def test_placement_and_spacing_use_the_coordinates_a_game_can_actually_load():
    ramp = terrain.Ground([[0, 1], [0, 1]], origin=(8388608, 0))
    scene = Scene("moor")
    ramp.place(scene, scene.asset("peg.gw.py"), at=(8388608.49, .2))
    peg, = ScenePlan.model_validate(scene.to_record(params={})).placements
    assert peg.at == (8388608., float(np.float32(.2)), 0.)
    plan = ramp.scatter(20, seed=43, prefix="tuft", spacing=.18)
    for i, p in enumerate(plan.accepted):
        x, y, z = p.at
        assert x == float(np.float32(x)) and y == float(np.float32(y))
        assert z == x - 8388608
        assert all(math.dist(q.at[:2], (x, y)) >= .18 for q in plan.accepted[:i])


def test_a_rotated_footprint_catches_peaks_missed_by_a_centre_and_corners():
    heights = np.zeros((11, 11))
    heights[5, 7] = 1.25
    ground = terrain.Ground(heights)
    support = ground.support((5, 5), (6, 5), turn=27)
    assert support.low == 0 and support.high == 1.25 and support.gap == 1.25
    assert support.slope_deg > 50
    scene = Scene("high_country")
    cabin = scene.asset("cabin.gw.py")
    with pytest.raises(ValueError, match="gap"):
        ground.place(scene, cabin, key="lodge", at=(5, 5), footprint=(6, 5), turn=27, max_gap=.02)
    assert not scene.to_record(params={})["placements"]
    level = ground.pad((5, 5), (6, 5), turn=27, height=.4, shoulder=.5)
    assert ground.at(7, 5).z == 1.25  # edits return another surface
    level.place(scene, cabin, key="lodge", at=(5, 5), footprint=(6, 5), turn=27, foot=-.2, clearance=.01, max_gap=0)
    placed, = ScenePlan.model_validate(scene.to_record(params={})).placements
    assert placed.key == "lodge" and placed.at == pytest.approx([5, 5, .61])
    with pytest.raises(ValueError, match="outside"):
        level.support((1, 1), (2, 2), turn=45)


def test_water_is_local_and_a_dry_centre_cannot_hide_a_wet_corner():
    ground = terrain.Ground(np.zeros((7, 8))).pool((1, 1, 2, 2), level=2)
    assert ground.at(1.5, 1.5).depth == 2
    assert ground.at(2.01, 1.5).depth == 0.0
    assert ground.support((2.5, 2.5), (1.4, 1.4)).depth == 2
    assert ground.support((4, 4), (1, 1)).depth == 0
    scene = Scene("lake")
    with pytest.raises(ValueError, match="water"):
        ground.place(scene, scene.asset("sign.gw.py"), at=(2.5, 2.5), footprint=(1.4, 1.4))
    assert ground.pools[0].mesh().kind == "mesh"


def test_seeded_planting_preserves_names_reports_omissions_and_respects_water_and_spacing():
    ground = terrain.Ground(np.zeros((17, 17))).pool((0, 0, 7, 8), level=1.)
    request = dict(seed=51, prefix="birch", spacing=1.8, exclude=[(10, 10, 3)])
    plan = ground.scatter(28, **request)
    assert plan == ground.scatter(28, **request)
    assert len(plan.accepted) == 28 and not plan.missing
    assert {"water", "spacing", "excluded"} <= {r.reason for r in plan.rejected}
    assert ground.scatter(10, **request).accepted == plan.accepted[:10]
    for i, t in enumerate(plan.accepted):
        assert len(t.key) <= 64 and t.at[2] == 0. and math.dist(t.at[:2], (10, 10)) >= 3
        assert all(math.dist(t.at, prior.at) >= 1.8 for prior in plan.accepted[:i])
    dry = terrain.Ground(np.zeros((17, 17))).scatter(28, **request)
    both = {t.key: t for t in (*dry.accepted, *dry.rejected)}
    assert all(t.at == both[t.key].at for t in plan.accepted if t.key in both)
    failed = ground.scatter(4, seed=0, prefix="pine", spacing=50, attempts=10)
    assert failed.missing == 3 and len(failed.rejected) == 9
    hill = terrain.Ground.from_function(lambda x, y: 3*x, cells=(8, 8))
    steep = hill.scatter(2, seed=14, prefix="grass", max_slope=35, attempts=7)
    assert steep.missing == 2 and {r.reason for r in steep.rejected} == {"slope"}


def test_a_graded_trail_and_a_repeatable_field_are_independent_of_the_drawing_device():
    def at(x, y):
        return terrain.noise(x, y, seed=46, spacing=4) + 3

    ground = terrain.Ground.from_function(at, cells=(20, 20), origin=(-5, -5), cell=.5)
    assert ground.at(-2.5, -1).z == pytest.approx(at(-2.5, -1))
    trail = ground.trail([(-4, -4, 1), (4, 4, 2)], width=1., shoulder=.5)
    assert trail.at(0, 0).z == 1.5 and trail.at(-4, 4) == ground.at(-4, 4)
    assert trail.mesh(tile=2).kind == "mesh"
    with pytest.raises(ValueError):
        ground.trail([(1, 1, 0), (1, 1, 2)], width=1, shoulder=.2)


@pytest.mark.parametrize("data,kw", [([[1], [1]], {}), ([[0, np.nan], [1, 2]], {}),
                                      ([[1, 1], [1, 2]], {"cell": 0}),
                                      ([[0, 1], [1, 2]], {"origin": (1.e9, 1.e9)})])
def test_invalid_or_unrepresentable_terrain_never_gets_placed(data, kw):
    with pytest.raises(ValueError):
        terrain.Ground(data, **kw)


def test_stable_keys_are_checked_even_when_reading_a_changed_plan():
    scene = Scene("canyon")
    handle = scene.asset("post.gw.py")
    scene.place(handle, key="West")
    with pytest.raises(ValueError, match="already used"):
        scene.place(handle, key="west")
    scene.place(handle, key="south")
    plan = scene.to_record(params={})
    plan["placements"][1]["key"] = "west"
    with pytest.raises(ValueError, match="keys must be unique"):
        ScenePlan.model_validate(plan)
