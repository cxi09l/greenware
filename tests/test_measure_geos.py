"""The measure answers or refuses in its own words when GEOS cannot join or overlap the shapes it is given.

GEOS (through Shapely) joins each view's triangles into one outline for the silhouettes and the strip cover,
and overlaps flush faces. Its exact join can fail on edges that nearly lie on one another. The measure then
joins again on a fine grid; if that fails too, the rows it could not measure say so, and the rest is returned.
"""

from pathlib import Path
import shutil

import pytest
import shapely

import greenware
from helpers.three_ways import mcp, sdk, three_ways

BOX = (
    "from greenware import Asset, box, drop\n\n"
    "def build(p):\n"
    "    a = Asset({name!r})\n"
    "    a.material('wood', base_color=(0.5, 0.4, 0.3))\n"
    "{body}"
    "    return a\n"
)


def program(workspace, name, body):
    path = workspace / "programs" / f"{name}.gw.py"
    path.write_text(BOX.format(name=name, body="".join(f"    {line}\n" for line in body.splitlines())),
                    encoding="utf-8")
    return f"programs/{path.name}"


NEAR_EDGES = Path(__file__).parent / "fixtures" / "geos" / "near_edges.gw.py"
TURN = {"turn_x": 0.7, "turn_y": 13.3, "turn_z": 101.9}


def measured_whole(full):
    assert "error" not in full, full
    for level in full["levels"]:
        assert len(level["silhouette"]["mean_area_m2"]) == 6 and "not_measured" not in level["silhouette"]
        assert level["cover"]["fractions"] and "not_measured" not in level["cover"]
        assert all(view["area_m2"] is not None and "note" not in view for view in level["silhouette"]["views"])


def test_a_view_with_edges_that_nearly_meet_is_measured_three_ways(workspace):
    # On the tested GEOS 3.14.1 the exact join of one view fails here; whether it does elsewhere depends on
    # rounding, so the test asks only for a whole answer. The tests below force both failures.
    shutil.copy(NEAR_EDGES, workspace / "programs")
    built = three_ways("build", program="programs/near_edges.gw.py", params=TURN)
    measured_whole(three_ways("measure", bundle=built["bundle"], detail="full"))


@pytest.mark.parametrize("turn", [(0.7, 13.3, 101.8), (0.7, 13.3, 102.0), (1.0, 13.3, 101.9), (0.7, 13.0, 101.9)])
def test_turns_near_it_are_measured_too(workspace, turn):
    shutil.copy(NEAR_EDGES, workspace / "programs")
    params = dict(zip(("turn_x", "turn_y", "turn_z"), turn))
    built = sdk("build", program="programs/near_edges.gw.py", params=params)
    measured_whole(sdk("measure", bundle=built["bundle"], detail="full"))


def test_the_rounded_join_differs_from_the_exact_one_only_by_its_grid():
    """Where both joins work, their areas agree to within the corners' movement."""
    import numpy as np

    from greenware.measure.projection import SNAP, _union

    rng = np.random.default_rng(7)
    triangles = rng.random((400, 3, 2)) - [0.5, 0.0]
    exact = shapely.union_all(shapely.polygons(triangles))
    rounded = shapely.union_all(shapely.polygons(triangles), grid_size=SNAP)
    assert _union(triangles).equals_exact(exact, 0)
    assert abs(rounded.area - exact.area) < 1e-6 and rounded.is_valid


def failing(real, *, rounded_too):
    """A stand-in for a Shapely call that fails as GEOS does: the exact call always, the rounded one if asked."""
    calls = []

    def call(*args, **kwargs):
        calls.append(kwargs.get("grid_size"))
        if kwargs.get("grid_size") is None or rounded_too:
            raise shapely.errors.GEOSException("TopologyException: found non-noded intersection (a test)")
        return real(*args, **kwargs)

    return call, calls


def test_a_view_whose_exact_join_fails_is_joined_again_on_a_fine_grid(workspace, monkeypatch):
    path = program(workspace, "pair", "a.part(box(.6,.4,.3), group='body', material='wood')\n"
                                      "a.part(box(.2,.2,.5), group='post', material='wood', at=(.1,0,.3))")
    bundle = sdk("build", program=path)["bundle"]
    exact = sdk("measure", bundle=bundle, detail="full")
    stand_in, calls = failing(shapely.union_all, rounded_too=False)
    monkeypatch.setattr(shapely, "union_all", stand_in)
    for route in (sdk, mcp):  # the CLI runs in another process, where the stand-in cannot reach
        rounded = route("measure", bundle=bundle, detail="full")
        assert "error" not in rounded
        (level,) = rounded["levels"]
        assert "not_measured" not in level["silhouette"] and "not_measured" not in level["cover"]
        # A corner moves at most half a billionth of the view: the numbers agree far below a millimetre.
        assert level["silhouette"]["mean_area_m2"] == pytest.approx(
            exact["levels"][0]["silhouette"]["mean_area_m2"], abs=1e-9)
        assert level["cover"]["fractions"] == pytest.approx(exact["levels"][0]["cover"]["fractions"], abs=1e-9)
    assert None in calls and 1e-9 in calls


def test_a_view_that_cannot_be_joined_says_so_and_the_rest_is_returned(workspace, monkeypatch):
    path = program(workspace, "solid", "a.part(box(.6,.4,.3), group='body', material='wood')")
    bundle = sdk("build", program=path)["bundle"]
    stand_in, _ = failing(shapely.union_all, rounded_too=True)
    monkeypatch.setattr(shapely, "union_all", stand_in)
    for route in (sdk, mcp):
        full = route("measure", bundle=bundle, detail="full")
        assert "error" not in full
        (level,) = full["levels"]
        assert level["triangles"] == 12 and level["closure"]["0"]["closed"]
        silhouette, cover = level["silhouette"], level["cover"]
        assert len(silhouette["views"]) == 16
        for view in silhouette["views"]:
            assert view["area_m2"] is None and view["note"].startswith("not measured: the triangles seen from this side")
        assert silhouette["mean_area_m2"] is None and "16 of 16 views could not be measured" in silhouette["note"]
        assert silhouette["mean_total_area_m2"] is None and silhouette["area_ratio_to_level_0"] is None
        assert "fractions" not in cover and "linear_runs" not in cover
        assert cover["note"] == silhouette["note"] and len(cover["not_measured"]) == 16
        assert cover["count"] == 3 and cover["against_level_0"] is None
    text = greenware.measure(bundle, detail="full").text()
    assert "silhouette: 16 of 16 views could not be measured" in text


def test_a_cover_target_that_cannot_be_measured_fails_in_plain_words(workspace, monkeypatch):
    stand_in, _ = failing(shapely.union_all, rounded_too=True)
    monkeypatch.setattr(shapely, "union_all", stand_in)
    body = ("a.part(box(.6,.6,.2), group='base', material='wood')\n"
            "a.part(box(.6,.6,.2), group='top', material='wood', at=(0,0,.4))\n"
            "a.levels(2, top=drop(1))\n")
    warned = program(workspace, "warned", body + "a.targets(cover_by_band=.1, warn='cover_by_band')")
    for route in (sdk, mcp):
        built = route("build", program=warned)
        assert "error" not in built
        (target,) = built["measures"]["targets"]
        assert not target["passed"] and target["warning"] and target["relative_difference"] is None
        assert target["message"] == "level 1: the strip cover of level 0 could not be measured, so this target " \
                                    "cannot be checked"
    assert "level 1 not measured against level 0" in greenware.build(program=warned).text()
    strict = program(workspace, "strict", body + "a.targets(cover_by_band=.1)")
    for route in (sdk, mcp):
        error = route("build", program=strict)["error"]
        assert error["code"] == "TARGET_FAILED" and "could not be measured" in error["message"]


FLUSH = ("a.part(box(.4,.4,.2), group='low', material='wood')\n"
         "a.part(box(.4,.4,.2), group='high', material='wood', at=(.1,0,0))")


def test_flush_faces_whose_exact_overlap_fails_are_overlapped_again_on_a_fine_grid(workspace, monkeypatch):
    bundle = sdk("build", program=program(workspace, "flush", FLUSH))["bundle"]
    exact = sdk("measure", bundle=bundle)["levels"][0]["flush_faces"]
    assert exact and all(row["area_m2"] > 0 for row in exact)
    stand_in, calls = failing(shapely.intersection, rounded_too=False)
    monkeypatch.setattr(shapely, "intersection", stand_in)
    for route in (sdk, mcp):
        assert route("measure", bundle=bundle)["levels"][0]["flush_faces"] == exact
    assert None in calls and 1e-7 in calls


def test_flush_faces_that_cannot_be_overlapped_say_so(workspace, monkeypatch):
    bundle = sdk("build", program=program(workspace, "flush", FLUSH))["bundle"]
    stand_in, _ = failing(shapely.intersection, rounded_too=True)
    monkeypatch.setattr(shapely, "intersection", stand_in)
    for route in (sdk, mcp):
        summary = route("measure", bundle=bundle)
        assert "error" not in summary
        (level,) = summary["levels"]
        assert level["triangles"] == 24
        (row,) = level["flush_faces"]
        assert row["area_m2"] is None and row["groups"] == ["low", "high"]
        assert row["note"].startswith("not measured: these parts have faces in one plane")
    assert "overlap area is unknown" in greenware.measure(bundle).text()


# M1-25's third review: the fine grid was tried only when the join failed. A failure after a good join, in the
# overlap with the height bands or in the clip to the 1.2 m strip, went straight to "not measured", with a note
# that said the fine grid had failed. The whole view is now tried again on the fine grid.
GRID_TWICE_TURNS = (1e-7, 1e-7, 1e-7)  # degrees about X, Y and Z
GRID_TWICE_SHIFT = 1e-9  # metres


def _turned(degrees):
    import numpy as np

    x, y, z = np.radians(degrees)
    rx = np.array([[1, 0, 0], [0, np.cos(x), -np.sin(x)], [0, np.sin(x), np.cos(x)]])
    ry = np.array([[np.cos(y), 0, np.sin(y)], [0, 1, 0], [-np.sin(y), 0, np.cos(y)]])
    rz = np.array([[np.cos(z), -np.sin(z), 0], [np.sin(z), np.cos(z), 0], [0, 0, 1]])
    return rz @ ry @ rx


def test_a_grid_given_twice_a_hair_apart_is_measured_in_every_view():
    """The review's case, as 64-bit points: a 1 m grid of 200 triangles, both sides, 1 cm apart, given twice, the
    second copy turned by 1e-7 degrees and shifted 1e-9 m. On the tested GEOS the exact join of two views worked
    but the clip to the strip then failed, and those views were left unmeasured. Each view is now measured,
    on the fine grid where the exact try fails."""
    import numpy as np

    from greenware.measure.projection import views

    g = np.array([[(i, j, 0), (i + 1, j, 0), (i + 1, j + 1, 0)] for i in range(10) for j in range(10)], float) / 10
    g = np.concatenate([g, g[:, [0, 2, 1]] + [0, 0, 0.01]])
    faces = np.concatenate([g, g @ _turned(GRID_TWICE_TURNS).T + GRID_TWICE_SHIFT])
    ((silhouette, cover),) = views([faces])
    assert "not_measured" not in silhouette and "not_measured" not in cover, silhouette.get("not_measured")
    assert all(view["area_m2"] is not None for view in silhouette["views"])
    # Seen from straight above it would be 1 m²; from the side, at elevation 0, the grid is a line 1 cm tall.
    ((single, _),) = views([g])
    assert silhouette["mean_area_m2"] == pytest.approx(single["mean_area_m2"], abs=1e-6)


def failing_after_a_good_join(name, *, rounded_too):
    """A stand-in for a Shapely call made after the join (`intersection` with the bands, or `clip_by_rect` to the
    strip) that fails as GEOS does when the join was exact, and on the fine grid too if asked."""
    real_union, real_call = shapely.union_all, getattr(shapely, name)
    last = {"grid": None}
    calls = []

    def union(*args, **kwargs):
        last["grid"] = kwargs.get("grid_size")
        return real_union(*args, **kwargs)

    def call(*args, **kwargs):
        calls.append(last["grid"])
        if last["grid"] is None or rounded_too:
            raise shapely.errors.GEOSException("IllegalArgumentException: Invalid number of points in LinearRing "
                                               "found 3 - must be 0 or >= 4 (a test)")
        return real_call(*args, **kwargs)

    return union, call, calls


@pytest.mark.parametrize("name", ["clip_by_rect", "intersection"])
def test_a_view_that_fails_after_its_join_is_measured_again_on_a_fine_grid(workspace, monkeypatch, name):
    bundle = sdk("build", program=program(workspace, "solid", "a.part(box(.6,.4,.3), group='body', material='wood')"))[
        "bundle"]
    exact = sdk("measure", bundle=bundle, detail="full")["levels"][0]
    union, call, calls = failing_after_a_good_join(name, rounded_too=False)
    monkeypatch.setattr(shapely, "union_all", union)
    monkeypatch.setattr(shapely, name, call)
    for route in (sdk, mcp):  # the CLI runs in another process, where the stand-in cannot reach
        (level,) = route("measure", bundle=bundle, detail="full")["levels"]
        assert "not_measured" not in level["silhouette"] and "not_measured" not in level["cover"]
        assert level["silhouette"]["mean_area_m2"] == pytest.approx(exact["silhouette"]["mean_area_m2"], abs=1e-9)
        # Counted once: a view whose exact try failed part way added nothing to the strip cover.
        assert level["cover"]["fractions"] == pytest.approx(exact["cover"]["fractions"], abs=1e-9)
    assert None in calls and 1e-9 in calls


@pytest.mark.parametrize("name", ["clip_by_rect", "intersection"])
def test_a_view_that_fails_after_its_join_on_both_grids_says_what_happened(workspace, monkeypatch, name):
    bundle = sdk("build", program=program(workspace, "solid", "a.part(box(.6,.4,.3), group='body', material='wood')"))[
        "bundle"]
    union, call, calls = failing_after_a_good_join(name, rounded_too=True)
    monkeypatch.setattr(shapely, "union_all", union)
    monkeypatch.setattr(shapely, name, call)
    (level,) = sdk("measure", bundle=bundle, detail="full")["levels"]
    failed = [view for view in level["silhouette"]["views"] if view["area_m2"] is None]
    assert failed and level["silhouette"]["mean_area_m2"] is None and "fractions" not in level["cover"]
    # The join worked; it was the measuring after it that failed, exactly and on the fine grid. The note says so.
    assert all(view["note"].startswith("not measured: the triangles seen from this side could not be joined into "
                                       "one outline and measured, exactly or on a fine grid") for view in failed)
    assert None in calls and 1e-9 in calls
