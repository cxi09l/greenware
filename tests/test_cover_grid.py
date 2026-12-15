"""MV-02: the grid cover measure, built beside today's polygon union for comparison. It is not wired into build, measure or targets; these tests hold the grid measure itself.

Hand-worked shapes are upright rectangles, single sided. At yaw t a rectangle spans x cos t + y sin t across from
the bounding box's centre, so each 10 cm row's strip cover is worked by hand: the length of the union of spans
inside +-0.6 m, integrated over the row's height, over 0.12 m2, averaged over the eight yaws.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from greenware.measure import projection, raster

YAWS = range(0, 360, 45)


def faces(rects):
    out = []
    for x0, x1, z0, z1, y in rects:
        a, b, c, d = (x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)
        out += [(a, b, c), (a, c, d)]
    return np.array(out, float)


def union_length(spans):
    total, reach = 0.0, -math.inf
    for a, b in sorted(spans):
        if b > reach:
            total, reach = total + b - max(a, reach), b
    return total


def by_hand(rects):
    """Each 10 cm row's strip cover, worked from the rectangles."""
    f = faces(rects).reshape(-1, 3)
    lo, hi = f.min(0), f.max(0)
    c = (lo + hi) / 2
    count = max(1, math.ceil(round((hi[2] - lo[2]) / 0.1, 6)))
    rows = np.zeros(count)
    zs = sorted({lo[2] + 0.1 * k for k in range(count + 1)} | {r[2] for r in rects} | {r[3] for r in rects})
    for yaw in YAWS:
        cs, sn = (round(fn(math.radians(yaw)), 15) for fn in (math.cos, math.sin))
        if cs == 0:
            continue  # every rectangle is seen edge on
        for za, zb in zip(zs, zs[1:]):
            if zb - za < 1e-12:
                continue
            zm = (za + zb) / 2
            spans = []
            for x0, x1, z0, z1, y in rects:
                if z0 <= zm <= z1:
                    p, q = sorted(((x0 - c[0]) * cs + (y - c[1]) * sn, (x1 - c[0]) * cs + (y - c[1]) * sn))
                    if min(q, 0.6) > max(p, -0.6):
                        spans.append((max(p, -0.6), min(q, 0.6)))
            row = min(count - 1, int(math.floor(round((zm - lo[2]) / 0.1, 9))))
            rows[row] += union_length(spans) * (zb - za) / (0.12 * len(YAWS))
    return rows


# The worst row of potted and bush on a 1 mm grid: 0.015 and 0.028 share points.
TOLERANCE = 0.0005  # 0.05 share points

BOARD = [(-0.5, 0.5, 0.0, 0.6, 0.0)]
SHAPES = {
    "board": BOARD,
    "ladder": [(-0.5, 0.5, 0.1 * k, 0.1 * k + 0.033, 0.0) for k in range(6)],
    "sheet with a hole": [(-0.5, 0.5, 0.0, 0.2, 0.0), (-0.5, 0.5, 0.4, 0.6, 0.0), (-0.5, -0.2, 0.2, 0.4, 0.0),
                          (0.2, 0.5, 0.2, 0.4, 0.0)],
    "two leaves, one plane": [(-0.3, 0.1, 0.0, 0.3, 0.0), (0.0, 0.4, 0.05, 0.35, 0.0)],
    "two leaves, 20 cm apart": [(-0.3, 0.1, 0.0, 0.3, 0.0), (0.05, 0.45, 0.05, 0.35, 0.2)],
}


def strip(levels, cell, **kw):
    return [np.array(cover["fractions"]) for _, cover in raster.views(levels, cell, **kw)]


@pytest.mark.parametrize("name", SHAPES)
def test_broad_shapes_match_the_hand_worked_cover(name):
    """Within 0.5% of each row's cover on a 1 mm grid; today's measure matches the same answers to 1e-12."""
    rects = SHAPES[name]
    hand = by_hand(rects)
    (got,) = strip([faces(rects)], 0.001)
    assert got == pytest.approx(hand, rel=0.005)
    ((_, exact),) = projection.views([faces(rects)])
    assert exact["fractions"] == pytest.approx(hand, abs=1e-12)


def test_the_board_by_hand():
    """A 1.0 x 0.6 m board: whole from yaw 0 and 180, edge on from 90 and 270, 0.707 m wide from the rest, so
    (2 x 1.0 + 4 x 0.7071) / 8 / 1.2 = 0.503 in every row, and its silhouettes are its area times the cosine."""
    expected = (2 + 4 * math.sqrt(0.5)) / 8 / 1.2
    assert by_hand(BOARD) == pytest.approx([expected] * 6, abs=1e-12)
    ((silhouette, cover),) = raster.views([faces(BOARD)], 0.002)
    assert cover["fractions"] == pytest.approx([expected] * 6, rel=0.002)
    for view in silhouette["views"]:
        yaw, elevation = math.radians(view["yaw_deg"]), math.radians(view["elevation_deg"])
        assert sum(view["area_m2"]) == pytest.approx(0.6 * abs(math.cos(yaw)) * math.cos(elevation), abs=0.0006)


def test_leaves_narrower_than_a_cell_are_caught_or_missed():
    """The grid's known weakness: a 3 mm leaf on a 1 cm grid falls between sample points (cover 0, against 0.15%
    by hand); on a 1 mm grid it is within 5% where the grid falls as anchored and within 30% wherever else it falls
    (24% measured), and a comb of such leaves within 10% (7.8% measured)."""
    leaf = [(-0.0015, 0.0015, 0.0, 0.5, 0.0)]
    hand = by_hand(leaf)
    (coarse,) = strip([faces(leaf)], 0.01)
    assert coarse.max() == 0.0
    for shift in (0.0, 0.25, 0.5, 0.75):
        (fine,) = strip([faces(leaf)], 0.001, offset=(shift, 0.0))
        assert fine == pytest.approx(hand, rel=0.05 if shift == 0.0 else 0.30)
    comb = [(-0.5 + 0.02 * k, -0.497 + 0.02 * k, 0.0, 0.6, 0.0) for k in range(50)]
    (got,) = strip([faces(comb)], 0.001)
    assert got == pytest.approx(by_hand(comb), rel=0.10)


def test_the_answer_has_todays_shape_and_frame():
    """Same keys, same views, same band edges and the same strip rows as today's measure, level by level."""
    levels = [faces(SHAPES["sheet with a hole"]), faces(BOARD)]
    exact, grid = projection.views(levels), raster.views(levels, 0.005)
    for (es, ec), (gs, gc) in zip(exact, grid):
        assert set(gc) == set(ec) and {k: gc[k] for k in gc if k != "fractions"} == {
            k: ec[k] for k in ec if k != "fractions"}
        assert len(gc["fractions"]) == len(ec["fractions"])
        assert set(gs) == set(es)
        for e, g in zip(es["views"], gs["views"]):
            assert (g["yaw_deg"], g["elevation_deg"], g["height_edges_m"]) == (
                e["yaw_deg"], e["elevation_deg"], e["height_edges_m"])
            assert sum(g["area_m2"]) == pytest.approx(sum(e["area_m2"]), rel=0.01, abs=1e-9)
    ((none, alone),) = raster.views([faces(BOARD)], 0.005, silhouette=False)
    assert none is None and alone == raster.views([faces(BOARD)], 0.005)[0][1]


def test_the_same_answer_twice():
    levels = [faces(SHAPES["two leaves, 20 cm apart"]), faces(SHAPES["ladder"])]
    assert raster.views(levels, 0.002) == raster.views(levels, 0.002)


def test_it_measures_where_the_union_needs_its_second_try_and_where_both_tries_fail(monkeypatch):
    """The review's grid given twice a hair apart, and a view GEOS cannot join at all: the grid has no join."""
    import shapely

    g = np.array([[(i, j, 0), (i + 1, j, 0), (i + 1, j + 1, 0)] for i in range(10) for j in range(10)], float) / 10
    g = np.concatenate([g, g[:, [0, 2, 1]] + [0, 0, 0.01]])
    twice = np.concatenate([g, g * (1 + 1e-9) + 1e-9])
    ((single, once),) = raster.views([g], 0.002)
    ((double, both),) = raster.views([twice], 0.002)
    assert both["fractions"] == pytest.approx(once["fractions"], abs=1e-9)
    # The grid lies flat, so only the elevation-20 views see it: the copy is counted once, and the union agrees.
    ((exact, _),) = projection.views([g])
    for view, alone, union in zip(double["views"], single["views"], exact["views"]):
        assert sum(view["area_m2"]) == pytest.approx(sum(alone["area_m2"]), rel=0.005, abs=1e-12)
        assert sum(view["area_m2"]) == pytest.approx(sum(union["area_m2"]), rel=0.01, abs=1e-12)

    def fail(*args, **kwargs):
        raise shapely.errors.GEOSException("TopologyException: found non-noded intersection")

    monkeypatch.setattr(shapely, "union_all", fail)
    ((_, still),) = raster.views([g], 0.002)
    assert still == once


def test_a_tall_asset_gives_runs_that_the_comparison_reads():
    """10,000 rows, given as runs as today's measure gives them past 4,096; level against level 0 reads them."""
    from greenware.measure.report import _cover_comparison

    corners = np.array([[x, y, z] for x in (-.3, .3) for y in (-.3, .3) for z in (-500, 500)], float)
    tri = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6],
           [0, 6, 4], [1, 5, 7], [1, 7, 3]]
    ((_, cover),) = raster.views([corners[np.array(tri)]], 0.01, silhouette=False)
    assert cover["count"] == 10000 and "fractions" not in cover
    expected = (0.6 + 0.6 * 2**0.5) / 2 / 1.2
    assert cover["linear_runs"][0][0] == 0 and cover["linear_runs"][-1][1] == 10000
    assert all(a == pytest.approx(expected, rel=0.02) for _, _, a, _ in cover["linear_runs"])
    assert _cover_comparison(cover, cover)["relative_difference"] == 0.0


@pytest.fixture(scope="module")
def plants(tmp_path_factory):
    """Two plants of the test set drawn in memory, without pictures: the faces of each level, as the report reads
    them for the measure."""
    import os
    import shutil
    from pathlib import Path

    from greenware.bundle.read import Bundle, decode_level
    from greenware.measure.surface import read_surfaces
    from greenware.ops.build import build_bundle

    work = tmp_path_factory.mktemp("plants")
    shutil.copytree(Path(__file__).parent / "programs", work / "programs")
    here = os.getcwd()
    os.chdir(work)
    try:
        got = {}
        for name in ("potted", "bush"):
            record, _, made = build_bundle(f"programs/{name}.gw.py")
            side = made["sidecar"]
            decoded = [decode_level(made["files"][lv["file"]]) for lv in side["levels"]]
            bundle = Bundle(Path("."), side, decoded, made["generation"])
            got[name] = [np.concatenate([s.faces for s in read_surfaces(bundle, k, record.parts)[0].values()])
                         for k in range(len(decoded))]
        return got
    finally:
        os.chdir(here)


@pytest.mark.parametrize("name", ["potted", "bush"])
def test_two_plants_agree_with_todays_measure(plants, name):
    """On a 1 mm grid every 10 cm row of every level is within TOLERANCE share points of today's cover."""
    levels = plants[name]
    exact = [np.array(cover["fractions"]) for _, cover in projection.views(levels)]
    grid = strip(levels, 0.001, silhouette=False)
    for e, g in zip(exact, grid):
        assert np.abs(g - e).max() <= TOLERANCE
