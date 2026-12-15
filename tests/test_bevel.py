"""M2-03: a bevel on marked edges of a mesh, without the CAD kernel.

The kinds and edge sets come from the code, so a new one is drawn by every test here."""
from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path

import manifold3d as m3
import numpy as np
import pytest

from greenware import Asset, bevel, box, capsule, cut, cylinder, drop, geom, intersect, join, loft, mesh, ribbon, sphere, sweep
from greenware.draw.kinds import _against_normals, draw_shape
from greenware.draw.mesh import place
from greenware.errors import Fault, GreenwareError
from greenware.record.binary import BinaryReader, BinaryStore
from greenware.record.edges import BEVELLED, EDGE_SETS
from greenware.record.limits import LIMITS
from greenware.record.schema import PartsRecord, ShapeRecord
from helpers.three_ways import every_route, sdk
from test_profile_solids import closed, no_slivers, volume
from test_source_edit import _each_way, _mark

W = 0.01
CUBE = np.array([(x, y, z) for x in (-.1, .1) for y in (-.1, .1) for z in (-.1, .1)])
CUBE_FACES = np.array([(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
                       (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)])
ELL = [(0, 0), (.3, 0), (.3, .12), (.12, .12), (.12, .3), (0, .3)]  # one inward corner
BEND = [(0, 0, 0), (.3, 0, 0), (.3, .3, 0)]
OCTA = np.array([(.2, 0, 0), (-.2, 0, 0), (0, .2, 0), (0, -.2, 0), (0, 0, .2), (0, 0, -.2)])
OCTA_FACES = np.array([(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)])


def _solid(m):
    o = m.to_mesh()
    # Module-level fixtures live until interpreter teardown. Own their arrays so the native mesh can close now.
    return mesh(np.asarray(o.vert_properties)[:, :3].copy(), np.asarray(o.tri_verts).astype(int), crease_deg=30)


def _block(x, y, z, at=(0, 0, 0)):
    return m3.Manifold.cube([x, y, z], True).translate(at)


# Meshes whose outward edges run into inward ones, which a bevel leaves sharp.
STEPS = _solid(_block(1, 1, .2) + _block(.6, .6, .2, (0, 0, .15)) + _block(.2, .2, .2, (0, 0, .3)))
CROSS = _solid(_block(1, .2, .2) + _block(.2, 1, .2) + _block(.2, .2, 1))
HOLED = _solid(_block(1, .1, 1) - _block(.4, 1, .4))

# Edges as sharp as a ramp's tip, and faces that are not flat.
RAMP = _solid(m3.Manifold.hull_points([(0, 0, 0), (.8, 0, 0), (0, .4, 0), (.8, .4, 0), (0, 0, .1), (0, .4, .1)]))


def star(twist):
    points = [(r * math.cos(i * math.pi / 5), r * math.sin(i * math.pi / 5)) for i, r in enumerate([.2, .09] * 5)]
    return sweep(points, [(0, 0, 0), (0, 0, .4)], twist=twist)


# For each kind a bevel takes: shapes of it, and the edge sets each one has edges in.
SHAPES = {
    "box": [(box(.4, .3, .2), EDGE_SETS), (box(.4, .3, .2, at=(1, 2, 3), turn=(20, 30, 40)), EDGE_SETS)],
    "cylinder": [(cylinder(.1, .3), ("top", "bottom", "all")), (cylinder(.1, .3, axis="-y", sides=6), ("top", "bottom", "all"))],
    "sweep": [(sweep((.05, .06), [(0, 0, 0), (.3, 0, 0)]), EDGE_SETS),
              (sweep((.05, .06), geom.rounded_path(BEND, .1)), EDGE_SETS), (sweep((.05, .05), BEND), EDGE_SETS),
              (sweep((.06, .06), [(0, 0, 0), (0, 0, .4)], twist=60), EDGE_SETS),
              (star(90), EDGE_SETS),
              (sweep((.06, .05), geom.arc(.3, 0, 330, samples=12), closed=True), ("sides", "all")),
              (sweep(geom.profile_circle(.05, sides=16), geom.arc(.3, 0, 90), crease_deg=45), ("top", "bottom", "all"))],
    "loft": [(loft([(.3, .2)], .25), EDGE_SETS), (loft([(.3, .3), (.2, .1)], .3, axis="+x"), EDGE_SETS),
             (loft([ELL], .2), EDGE_SETS),
             (loft([geom.profile_circle(r, sides=16) for r in (.06, .09, .06)], path=[(0, 0, 0), (0, 0, .2), (.1, 0, .4)],
                   crease_deg=45), ("top", "bottom", "all"))],
    "mesh": [(mesh(CUBE, CUBE_FACES), EDGE_SETS), (mesh(CUBE, CUBE_FACES, crease_deg=30), EDGE_SETS),
             (mesh(OCTA, OCTA_FACES, crease_deg=30), ("sides", "all")),
             (STEPS, EDGE_SETS), (CROSS, EDGE_SETS), (HOLED, EDGE_SETS),
             (RAMP, EDGE_SETS)],
}
CASES = [pytest.param(shape, edges, id=f"{kind}{i}-{edges}") for kind, made in SHAPES.items()
         for i, (shape, _) in enumerate(made) for edges in made[i][1]]
NONE = [pytest.param(shape, edges, id=f"{kind}{i}-{edges}") for kind, made in SHAPES.items()
        for i, (shape, _) in enumerate(made) for edges in EDGE_SETS if edges not in made[i][1]]


def drawn(shape, level=0):
    store = BinaryStore()
    record = store.record_shape(shape)
    ShapeRecord.model_validate(record)
    _, blob = store.finish("shape")
    return draw_shape(record, level, binary=BinaryReader(blob) if blob else None)


def sound(m):
    for offset in ((0, 0, 0), (3, -2, 40)):  # as the GLB holds it, at the origin and far from it
        moved = m.transformed(place(offset))
        moved.positions = moved.positions.astype(np.float32)
        assert closed(moved), offset
        assert no_slivers(moved) and not len(_against_normals(moved.positions, moved.normals, moved.indices)), offset
    assert volume(m) > 0 and np.allclose(np.linalg.norm(m.normals, axis=1), 1)
    for array in (m.positions, m.normals, m.uv0):
        assert np.all(np.isfinite(array))


def manifold(m):
    _, first, weld = np.unique(np.round(m.positions, 9), axis=0, return_index=True, return_inverse=True)
    solid = m3.Manifold(m3.Mesh64(m.positions[first], weld.ravel()[m.indices].astype(np.uint64)))
    assert solid.status() == m3.Error.NoError
    return solid


def only_takes_away(m, plain):
    added = manifold(m) - manifold(plain)
    assert added.volume() <= 1e-9 * max(added.surface_area(), 1e-6)  # under the nanometre places are rounded to


def merged_by_unreal(m):
    """How many pairs of vertices Unreal's mesh build may take for one, with one UV: one place and normal, and every UV,
    value and colour the same or within 1/1024 of it (StaticMeshBuilder.cpp, AreVerticesEqual)."""
    held = [m.normals, m.uv0, *(v[:, None] for v in m.values.values()), *([] if m.colors is None else [m.colors])]
    rows = np.column_stack(held).astype(np.float32)
    near = np.r_[np.full(3, 2e-5), np.full(rows.shape[1] - 3, 1 / 1024)]
    _, at = np.unique(m.positions.astype(np.float32), axis=0, return_inverse=True)
    order, found = np.argsort(at.ravel(), kind="stable"), 0
    for apart in range(1, len(order)):
        a, b = order[:-apart], order[apart:]
        here = at.ravel()[a] == at.ravel()[b]
        if not here.any():
            return found
        found += int(np.all(np.abs(rows[a[here]] - rows[b[here]]) <= near, axis=1).sum())


def tris(m):
    return m.positions[m.indices.astype(int)]


def test_every_kind_the_code_names_is_drawn_here():
    assert set(SHAPES) == set(BEVELLED)


@pytest.mark.parametrize("segments", range(1, LIMITS["bevel_segments"] + 1))
@pytest.mark.parametrize("shape,edges", CASES)
def test_the_result_is_closed_at_every_level_and_the_bevel_goes_a_segment_at_a_time(shape, edges, segments):
    part = bevel(shape, W, edges=edges, segments=segments)
    counts = []
    for level in range(5):
        m, plain = drawn(part, level), drawn(shape, level)
        sound(m)
        if level >= segments:  # the bevel has gone: the plain shape exactly
            np.testing.assert_array_equal(m.positions, plain.positions)
            np.testing.assert_array_equal(m.normals, plain.normals)
            np.testing.assert_array_equal(m.indices, plain.indices)
        else:
            assert not merged_by_unreal(m)
            only_takes_away(m, plain)
            lo, hi = m.positions.min(axis=0), m.positions.max(axis=0)
            assert np.all(lo >= plain.positions.min(axis=0) - 1e-9) and np.all(hi <= plain.positions.max(axis=0) + 1e-9)
        counts.append(len(m.indices) - len(plain.indices))
    assert counts[0] > 0 and all(a > b or a == b == 0 for a, b in zip(counts, counts[1:])), counts


@pytest.mark.parametrize("shape,edges", NONE)
def test_a_set_with_no_edge_is_refused_and_the_step_builds(shape, edges):
    with pytest.raises(Fault, match="found none") as refused:
        drawn(bevel(shape, W, edges=edges))
    assert "edges='all'" in refused.value.next
    sound(drawn(bevel(shape, W, edges="all")))


@pytest.mark.parametrize("segments", (1, 2, 3))
def test_a_box_bevel_has_its_width_and_its_volume(segments):
    x, y, z, w = .4, .3, .2, .02
    for edges, runs in {"top": 0, "sides": 1, "all": 2}.items():
        m = drawn(bevel(box(x, y, z), w, edges=edges, segments=segments))
        faces = tris(m)
        normal = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
        top = faces[(normal[:, 2] > 0) & np.all(np.isclose(faces[:, :, 2], z / 2), axis=1)]
        reach = top.reshape(-1, 3).max(axis=0)
        want = (x / 2, y / 2) if edges == "sides" else (x / 2 - w, y / 2 - w)
        assert reach[:2] == pytest.approx(want, abs=1e-9)
        side = faces[(normal[:, 0] > 0) & np.all(np.isclose(faces[:, :, 0], x / 2), axis=1)].reshape(-1, 3)
        assert side[:, 1].max() == pytest.approx(y / 2 - (w if edges != "top" else 0), abs=1e-9)
        assert side[:, 2].max() == pytest.approx(z / 2 - (w if edges != "sides" else 0), abs=1e-9)
    # Upright edges cut by a strip at each step of the quarter circle.
    steps = drawn(bevel(box(x, y, z), w, edges="sides", segments=segments))
    corner = w * w - w * w * (math.sin(math.pi / 2 / segments) * segments / 2)
    if segments < 3:  # at three, the strips are not quite alike in width
        assert volume(steps) == pytest.approx((x * y - 4 * corner) * z, rel=1e-9)


@pytest.mark.parametrize("seed", range(4))
def test_no_corner_of_a_sharp_shape_stands_out_of_it(seed):
    rng, built = np.random.default_rng(seed), 0
    for _ in range(12):
        points = rng.normal(size=(int(rng.integers(4, 10)), 3)) * (.2, .2, .2 * 10 ** rng.uniform(-1, 0))
        shape = _solid(m3.Manifold.hull_points(points))
        plain = drawn(shape)
        flat = np.cross(*(tris(plain)[:, i] - tris(plain)[:, 0] for i in (1, 2)))
        flat /= np.linalg.norm(flat, axis=1)[:, None]
        for segments in (1, 2, 3):
            try:
                m = drawn(bevel(shape, .004, segments=segments))
            except Fault:
                continue
            out = m.positions @ flat.T - np.einsum("ij,ij->i", flat, tris(plain)[:, 0])
            assert out.max() < 1e-7  # of a convex shape: no point in front of any face
            built += 1
    assert built > 24


@pytest.mark.parametrize("twist", (-180, 180, 270))
@pytest.mark.parametrize("segments", (1, 2, 3))
def test_inward_corners_grow_no_spikes(twist, segments):
    only_takes_away(drawn(bevel(star(twist), .006, segments=segments)), drawn(star(twist)))


@pytest.mark.parametrize("twist", (2, 20, 45, 60))
@pytest.mark.parametrize("segments", (2, 3))
def test_a_twisted_bar_has_no_notches_in_its_corners(twist, segments):
    """Its sides fold a little inward, so its corners count as hollow ones."""
    bar = manifold(drawn(bevel(sweep((.1, .1), [(0, 0, 0), (0, 0, .5)], twist=twist), .012, segments=segments)))
    end = bar.trim_by_plane((0, 0, 1), .4878)
    assert end.hull().volume() - end.volume() < .3 * .012 ** 3


@pytest.mark.parametrize("segments", (1, 2))
def test_a_box_cut_by_a_turned_box_only_loses(segments):
    """Its pocket's walls meet the box at every angle."""
    rng, built = np.random.default_rng(2), 0
    for _ in range(40):
        tool = m3.Manifold.cube([.15] * 3, True).rotate(rng.uniform(-60, 60, 3)).translate(rng.uniform(-1, 1, 3) * (.2, .15, .1))
        shape = _solid(_block(.4, .3, .2) - tool)
        try:
            m = drawn(bevel(shape, .005, segments=segments))
        except Fault:
            continue
        only_takes_away(m, drawn(shape))
        built += 1
    assert built > 15


@pytest.mark.parametrize("segments", (2, 3))
def test_the_profile_is_round_and_a_corner_of_three_is_a_ball(segments):
    half, w = np.array([.2, .15, .1]), .03
    m = drawn(bevel(box(*(2 * half)), w, segments=segments))
    core = half - w
    off = np.abs(m.positions) - core
    out = np.all(off > 1e-9, axis=1) | (np.sum(off > 1e-9, axis=1) == 2)
    assert out.sum() > 20
    np.testing.assert_allclose(np.linalg.norm(np.maximum(off[out], 0), axis=1), w, rtol=5e-3)


def test_a_cylinder_rim_is_the_far_one_and_its_sides_stay_round():
    m = drawn(bevel(cylinder(.1, .3, axis="-y"), .02, edges="top", segments=1))
    tip, foot = m.positions[np.isclose(m.positions[:, 1], -.3)], m.positions[np.isclose(m.positions[:, 1], 0)]
    assert np.linalg.norm(tip[:, [0, 2]], axis=1).max() == pytest.approx(.08, abs=1e-3)
    assert np.linalg.norm(foot[:, [0, 2]], axis=1).max() == pytest.approx(.1, abs=1e-9)


def test_an_inward_corner_stays_sharp_and_only_outward_ones_are_cut():
    plain, m = drawn(loft([ELL], .2)), drawn(bevel(loft([ELL], .2), W, edges="sides"))
    inward = np.all(np.isclose(m.positions[:, :2], (.12, .12)), axis=1)
    assert inward.any() and np.isclose(plain.positions[:, :2], (0, 0)).all(axis=1).any()
    assert not np.isclose(m.positions[:, :2], (0, 0), atol=1e-3).all(axis=1).any()


def test_the_angle_chooses_edges_and_is_measured_between_the_faces():
    house = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1),
                      (0, -1, 1.4), (0, 1, 1.4)])
    faces = np.array([(0, 3, 2), (0, 2, 1), (0, 1, 5), (0, 5, 4), (4, 5, 8), (2, 3, 7), (2, 7, 6), (6, 7, 9),
                      (1, 2, 6), (1, 6, 5), (3, 0, 4), (3, 4, 7), (5, 6, 9), (5, 9, 8), (4, 8, 9), (4, 9, 7)])
    shape = mesh(house, faces, crease_deg=10)
    ridge = 2 * math.degrees(math.atan(.4))  # the ridge turns 43.6 degrees, the eaves 68.2, the walls' corners 90
    for angle, has_ridge, has_eave in ((ridge - 1, False, False), (ridge + 1, True, False), (80, True, True)):
        m = drawn(bevel(shape, .05, angle=angle))
        sound(m)
        p = np.abs(m.positions)
        assert np.all(np.isclose(p[:, [0, 2]], (0, 1.4)), axis=1).any() == has_ridge, angle
        assert np.all(np.isclose(p[:, [0, 2]], (1, 1)), axis=1).any() == has_eave, angle
    with pytest.raises(Fault, match="found none") as refused:
        drawn(bevel(shape, .05, angle=100))
    assert "leave angle out" in refused.value.next


# A width too large ------------------------------------------------------------------------------------------------

TOO_WIDE = [pytest.param(shape, edges, id=f"{kind}{i}-{edges}") for kind, made in SHAPES.items()
            for i, (shape, sets) in enumerate(made) for edges in sets]


@pytest.mark.parametrize("shape,edges", TOO_WIDE)
def test_a_width_too_large_names_the_largest_and_that_one_builds(shape, edges):
    with pytest.raises(Fault, match=r"does not fit .* the largest that fits is ") as refused:
        drawn(bevel(shape, 1.0, edges=edges))
    width = float(re.search(r"^write width=([0-9.e-]+) in this bevel, then build again$", refused.value.next)[1])
    assert f"{width!r} m" in str(refused.value)
    sound(drawn(bevel(shape, width, edges=edges)))
    with pytest.raises(Fault, match="does not fit"):
        drawn(bevel(shape, width * 1.02, edges=edges))


def follow(workspace, program):
    """Build a program with a bevel `width=W`, follow the refusal word for word, and build again."""
    path = workspace / "programs" / "wide.gw.py"
    path.write_text(program, encoding="utf-8")
    error = sdk("build", program="programs/wide.gw.py")["error"]
    width = re.fullmatch(r"write width=([0-9.e-]+) in this bevel, then build again", error["next"])[1]
    path.write_text(program.replace("width=W", f"width={width}"), encoding="utf-8")
    built = sdk("build", program="programs/wide.gw.py")
    assert "error" not in built, (width, built)
    return error, float(width), built


SPUN = "sweep((.1, .03), [(0, 0, 0), (0, 0, .4)], twist=270)"


@pytest.mark.parametrize("shape,edges,segments", [("cylinder(.1, .3)", "top", 2), ("cylinder(.1, .3)", "top", 3),
                                                  (SPUN, "all", 3)])
def test_the_largest_named_fits_every_far_level_that_draws_the_bevel(workspace, shape, edges, segments):
    head = "from greenware import Asset, bevel, cylinder, sweep\nW = .12\n\n\ndef build(p):\n    a = Asset('wide')\n"
    part = f"    a.part(bevel({shape}, width=W, edges='{edges}', segments={segments}), group='post', material='wood')\n"
    error, width, built = follow(workspace, head + part + "    a.levels(count=3)\n    return a\n")
    assert "the largest that fits at every level that draws it is" in error["message"]
    assert len(built["levels"]) == 3
    alone = follow(workspace, head + part + "    return a\n")[1]  # with no far level, more fits
    assert alone > width


def lid():
    """A hollow lid of 4 mm, open below."""
    def corners(x, y, z):
        return [(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0), (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]

    shell = [(0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7), (4, 5, 6), (4, 6, 7)]
    rim = [t for i in range(4) for j in [(i + 1) % 4] for t in ((i, i + 8, j), (j, i + 8, j + 8))]
    return np.array(corners(.2, .15, .06) + corners(.196, .146, .056)), np.array(
        shell + [(a + 8, c + 8, b + 8) for a, b, c in shell] + rim)


@pytest.mark.parametrize("segments,width,level", [(1, .009, 0), (2, .016, 0), (2, .012, 1), (3, .012, 2)])
def test_a_bevel_that_breaks_through_a_thin_wall_is_refused_at_every_level(segments, width, level):
    def cut(w, k):
        return drawn(bevel(mesh(*lid(), crease_deg=30), w, edges="top", segments=segments), k)

    for k in range(level):
        cut(width, k)  # rounder there, it stays in the wall
    with pytest.raises(Fault, match="push one face of this mesh through another; the largest that fits is") as refused:
        cut(width, level)
    sound(cut(float(re.search(r"width=([0-9.]+)", refused.value.next)[1]), level))


def test_a_thin_wall_holds_for_every_far_level_of_a_build(workspace):
    points, faces = (a.tolist() for a in lid())
    program = ("import numpy as np\nfrom greenware import Asset, bevel, mesh\nW = .012\n"
               f"P, F = np.array({points}), np.array({faces})\n\n\ndef build(p):\n    a = Asset('wide')\n"
               "    a.part(bevel(mesh(P, F, crease_deg=30), width=W, edges='top'), group='lid', material='metal')\n")
    error, width, built = follow(workspace, program + "    a.levels(count=3)\n    return a\n")
    assert "through another" in error["message"] and width <= .008 and len(built["levels"]) == 3
    (workspace / "programs" / "wide.gw.py").write_text(program + "    return a\n", encoding="utf-8")
    assert "error" not in sdk("build", program="programs/wide.gw.py")  # level 0 alone keeps to the wall


def test_a_mesh_that_crosses_itself_says_so_bevelled_or_not(workspace):
    program = ("import numpy as np\nfrom greenware import Asset, bevel, mesh\n"
               f"P, F = np.array({CUBE.tolist()}), np.array({CUBE_FACES.tolist()})\n"
               "TWO = mesh(np.vstack([P, P + .05]), np.vstack([F, F + 8]), crease_deg=30, at=(1, 0, 0), turn=(0, 0, 30))\n"
               "\n\ndef build(p):\n    a = Asset('two')\n"
               "    a.part(SHAPE, group='two', material='wood', at=(0, 0, .5))\n    return a\n")
    said = []
    for shape in ("TWO", "bevel(TWO, .004)"):
        (workspace / "programs" / "two.gw.py").write_text(program.replace("SHAPE", shape), encoding="utf-8")
        said.append(sdk("build", program="programs/two.gw.py")["warnings"])
    assert said[0] == said[1] and len(said[0]) == 1 and "crosses itself" in said[0][0], said


def test_a_refusal_is_found_in_a_few_tries(monkeypatch):
    from greenware.draw.bevel import _Bevel

    tries, built = [], _Bevel.built
    monkeypatch.setattr(_Bevel, "built", lambda self, *a, **kw: tries.append(a) or built(self, *a, **kw))
    with pytest.raises(Fault, match="largest that fits"):
        drawn(bevel(box(1, 1, 1), 1.0))
    assert len(tries) < 16


def test_the_largest_on_a_box_is_half_its_shortest_side():
    with pytest.raises(Fault) as refused:
        drawn(bevel(box(.4, .3, .2), .5))
    assert float(re.search(r"width=([0-9.]+)", refused.value.next)[1]) == pytest.approx(.1, rel=.02)


@pytest.mark.parametrize("make,says", [
    (lambda: bevel(box(1, 1, 1), 0), "width"), (lambda: bevel(box(1, 1, 1), float("nan")), "width"),
    (lambda: bevel(box(1, 1, 1), True), "width"), (lambda: bevel(box(1, 1, 1), "2"), "width"),
    (lambda: bevel(box(1, 1, 1), .1, edges="front"), "edges must be one of top, bottom, sides, all"),
    (lambda: bevel(box(1, 1, 1), .1, edges=["top"]), "edges must be one of"),
    (lambda: bevel(box(1, 1, 1), .1, angle=180), "angle"), (lambda: bevel(box(1, 1, 1), .1, angle=0), "angle"),
    (lambda: bevel(box(1, 1, 1), .1, segments=4), "segments"), (lambda: bevel(box(1, 1, 1), .1, segments=0), "segments"),
    (lambda: bevel(box(1, 1, 1), .1, segments=1.5), "segments"), (lambda: bevel(box(1, 1, 1), .1, segments=True), "segments"),
    (lambda: bevel(box(1, 1, 1, radius=.1), .1), "leave out its radius"),
    (lambda: bevel(sphere(1), .1), "not a sphere"), (lambda: bevel(capsule(.1, 1), .1), "not a capsule"),
    (lambda: bevel(ribbon(1, 1), .1), "not a ribbon"), (lambda: bevel(bevel(box(1, 1, 1), .1), .1), "not a bevel"),
    (lambda: bevel(mesh(CUBE, CUBE_FACES, two_sided=True), .01), "two_sided"),
])
def test_a_bad_call_is_refused_by_the_author_and_by_the_record(make, says):
    with pytest.raises((ValueError, TypeError), match=says):
        make()


def test_the_record_refuses_what_the_author_would():
    good = bevel(box(1, 1, 1), .1).to_record()
    ShapeRecord.model_validate(good)
    for change in ({"width": 0}, {"width": True}, {"edges": "front"}, {"edges": ["all"]}, {"angle": 200}, {"segments": 4},
                   {"segments": 2.0}, {"extra": 1}):
        with pytest.raises(ValueError):
            ShapeRecord.model_validate({**good, "params": {**good["params"], **change}})
    for operands in (None, [], [box(1, 1, 1).to_record()] * 2, [sphere(1).to_record()]):
        with pytest.raises(ValueError):
            ShapeRecord.model_validate({**good, "operands": operands})


def test_an_open_mesh_is_refused_plainly():
    with pytest.raises(Fault, match="not closed") as refused:
        drawn(bevel(mesh(CUBE, CUBE_FACES[:-1]), .01))
    assert "fill the holes" in refused.value.next


# What each corner carries -----------------------------------------------------------------------------------------

def test_flat_faces_stay_flat_and_the_strip_turns_between_them():
    m = drawn(bevel(box(.4, .3, .2), .02, segments=2))
    p, n = m.positions, m.normals
    half = np.array([.2, .15, .1])
    for axis in range(3):
        for t in m.indices.astype(int):
            if np.all(np.isclose(np.abs(p[t, axis]), half[axis])):  # a triangle on a face of the box
                np.testing.assert_allclose(np.abs(n[t, axis]), 1, atol=1e-9)
    strip = np.isclose(np.abs(p[:, 0]), .2 - .02 * (1 - math.sqrt(.5))) & (np.abs(p[:, 1]) < .1301) & (p[:, 2] > 0)
    assert strip.any()
    np.testing.assert_allclose(np.abs(n[strip][:, [0, 2]]), math.sqrt(.5), atol=1e-6)


def test_a_mesh_shaded_smoothly_over_its_edges_gets_flat_faces_where_it_is_cut():
    m = drawn(bevel(mesh(CUBE, CUBE_FACES), .01))
    for axis in range(3):
        for t in m.indices.astype(int):
            if np.all(np.isclose(np.abs(m.positions[t, axis]), .1)):
                np.testing.assert_allclose(np.abs(m.normals[t, axis]), 1, atol=1e-9)


def test_supplied_normals_stay_on_the_faces():
    corners = np.vstack([CUBE[f] for f in CUBE_FACES])
    normals = np.repeat(np.cross(corners[1::3] - corners[0::3], corners[2::3] - corners[0::3]), 3, axis=0)
    m = drawn(bevel(mesh(corners, np.arange(36).reshape(-1, 3), normals=normals), .01))
    sound(m)
    flat = np.isclose(np.abs(m.positions), .1).sum(axis=1) == 1
    assert (np.isclose(np.abs(m.normals[flat]), 1).sum(axis=1) == 1).sum() >= 24


def test_texture_places_values_and_colours_stay_where_they_were():
    """On each face, what a vertex carries is what the plain face carries there; on the bevel it lies between."""
    rng = np.random.default_rng(3)
    corners = np.vstack([CUBE[f] for f in CUBE_FACES])
    at = lambda p: p @ np.array([1.5, 2.0, .7]) + .5
    uv = np.column_stack([corners @ np.array([1, .3, .2]), corners @ np.array([.1, 1, .6])])
    colours = np.column_stack([at(corners) / 2, np.full(36, .25), rng.uniform(size=1).repeat(36)])
    shape = mesh(corners, np.arange(36).reshape(-1, 3), uv0=uv, colors=colours, values={"wear": at(corners)}, crease_deg=30)
    m = drawn(bevel(shape, .02, segments=3))
    sound(m)
    face = np.isclose(np.abs(m.positions), .1).sum(axis=1) == 1
    p = m.positions
    assert face.sum() > 24
    np.testing.assert_allclose(m.values["wear"][face], at(p[face]), atol=1e-6)
    np.testing.assert_allclose(m.colors[face][:, 0], at(p[face]) / 2, atol=1e-6)
    np.testing.assert_allclose(m.colors[:, 1], .25, atol=1e-6)
    assert np.all(m.values["wear"] >= at(CUBE).min() - 1e-6) and np.all(m.values["wear"] <= at(CUBE).max() + 1e-6)
    for t in (t for t in m.indices.astype(int) if np.isclose(np.abs(p[t]), .1).all(axis=0).any()):
        np.testing.assert_allclose(m.uv0[t], np.column_stack([p[t] @ np.array([1, .3, .2]), p[t] @ np.array([.1, 1, .6])]), atol=1e-6)


def test_corners_whose_textures_all_but_meet_are_one_where_a_bevel_is():
    """Unreal would give both one texture place, and only there."""
    def corners(apart, wear=0.0, red=0.0):
        second = np.tile(np.repeat([0.0, 1.0], 3), 6)  # each face's second triangle
        uv = CUBE[CUBE_FACES.ravel()] @ np.array([[1, 0], [.3, 1], [.7, .2]]) + second[:, None] * (apart, 0)
        colours = np.column_stack([second * red, np.zeros((36, 2)), np.ones(36)])
        m = drawn(bevel(mesh(CUBE[CUBE_FACES.ravel()], np.arange(36).reshape(-1, 3), uv0=uv, colors=colours,
                             values={"wear": second * wear}, crease_deg=30), .02))
        sound(m)
        return len(m.positions)

    assert corners(0) == corners(.0009) == corners(-.0009) < corners(.0011) == corners(.9991) == corners(-.9991)
    for differ in {"wear": .5}, {"red": .5}:
        assert corners(.0009, **differ) > corners(.0009)


def test_a_box_keeps_its_texture_square():
    plain, m = drawn(box(.4, .3, .2)), drawn(bevel(box(.4, .3, .2), .02))
    assert m.uv0.min() >= -1e-9 and m.uv0.max() <= 1 + 1e-9
    top = np.unique([t for t in m.indices.astype(int) if np.isclose(m.positions[t, 2], .1).all()])
    np.testing.assert_allclose(m.uv0[top], m.positions[top][:, :2] / (.4, .3) + .5, atol=1e-9)
    assert plain.uv0.max() == 1


# Parts, Booleans and levels ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("make", (cut, join, intersect))
def test_a_bevelled_shape_goes_into_a_boolean(make):
    m = drawn(make(bevel(box(.4, .3, .2), .02), bevel(cylinder(.05, .5, at=(0, 0, -.25)), .01)))
    assert closed(m) and volume(m) > 0


def test_a_turned_shape_is_bevelled_before_it_is_turned():
    shape = box(.4, .3, .2)
    upright, over = drawn(bevel(shape, .02, edges="top")), drawn(bevel(box(.4, .3, .2, turn=(180, 0, 0)), .02, edges="top"))
    np.testing.assert_allclose(over.positions, upright.positions * (1, -1, -1), atol=1e-12)
    placed = drawn(bevel(shape, .02, edges="top", at=(1, 2, 3), turn=(0, 0, 90)))
    np.testing.assert_allclose(placed.positions, upright.positions[:, [1, 0, 2]] * (-1, 1, 1) + (1, 2, 3), atol=1e-12)


PROGRAM = """from greenware import Asset, bevel, box, cylinder, drop, hinge

PARAMS = {"w": 0.012}


def build(p):
    a = Asset("bevelled")
    lid = a.part(bevel(box(0.4, 0.3, 0.2), p.w, segments=3), group="lid", material="metal", key="cover",
                 moves=hinge("x", (0, 90)))
    a.part(bevel(cylinder(0.04, 0.1), 0.006, edges="top"), group="knob", material="stone", on=lid, at=(0, 0, 0.1))
    a.attach("grip", on=lid)
    a.levels(count=5)
    a.targets(triangles={0: 480, 1: 260, 2: 120, 3: 60}, closed=["lid", "knob"])
    return a
"""


def test_a_bevelled_part_builds_alike_on_all_three_routes(workspace):
    (workspace / "programs" / "bevelled.gw.py").write_text(PROGRAM, encoding="utf-8")
    built = every_route("build", program="programs/bevelled.gw.py")
    assert "error" not in built, built
    assert not built["warnings"], built["warnings"]
    met = built["measures"]["targets"]
    assert sorted(row["level"] for row in met if row["name"] == "triangles") == [0, 1, 2, 3]
    assert all(row["passed"] for row in met), met
    import json

    side = json.loads((Path(built["bundle"]) / "bevelled.gw.json").read_text(encoding="utf-8"))
    assert {"key": "cover", "node": "cover"}.items() <= side["joints"][0].items()
    assert side["attachments"][0]["key"] == "cover"
    counts = [level["triangles"] for level in side["levels"]]
    assert len(counts) == 4 and counts == sorted(counts, reverse=True) and len(set(counts)) == 4, counts
    details = [level["detail_m"] for level in side["levels"][:-1]]
    assert details == pytest.approx([.004, .006, .012], abs=1e-6)  # a strip of the lid, of it again, then the last
    from conftest import validate_glbs

    for report in validate_glbs(sorted((workspace / built["bundle"]).glob("*.glb"))):
        assert report["errors"] == 0 and report["warnings"] == 0, report
    assert sdk("check", bundle=built["bundle"])["ok"]


def test_every_segment_gets_a_level_even_next_to_another_switch(workspace):
    """A group that goes and a bevel that loses a segment can switch close together: both are made."""
    (workspace / "programs" / "close.gw.py").write_text(
        "from greenware import Asset, bevel, box, cylinder, drop\n\n\ndef build(p):\n    a = Asset('close')\n"
        "    a.part(box(.3, .02, .2), group='sign', material='wood', at=(0, 0, .6))\n"
        "    a.part(bevel(cylinder(.25, .5), .004, edges='top', segments=3), group='post', material='wood')\n"
        "    a.levels(count=5, sign=drop(1))\n"
        "    a.targets(triangles={0: 528, 1: 284, 2: 140, 3: 60})\n    return a\n", encoding="utf-8")
    built = every_route("build", program="programs/close.gw.py")
    assert "error" not in built, built
    met = [row for row in built["measures"]["targets"] if row["name"] == "triangles"]
    assert [row["level"] for row in met if row["passed"]] == [0, 1, 2, 3], met


def test_a_refusal_followed_word_for_word_builds_on_all_three_routes(workspace):
    program = workspace / "programs" / "bevelled.gw.py"
    program.write_text(PROGRAM.replace('"w": 0.012', '"w": 0.2'), encoding="utf-8")
    error = every_route("build", program="programs/bevelled.gw.py")["error"]
    assert error["code"] == "BAD_GEOMETRY" and "(lid)" in error["message"], error
    width = re.search(r"write width=([0-9.e-]+) in this bevel", error["next"])[1]
    program.write_text(PROGRAM.replace("p.w, segments", f"width={width}, segments"), encoding="utf-8")
    assert "error" not in sdk("build", program="programs/bevelled.gw.py")


def record(a):
    return PartsRecord.model_validate(a.to_record(source="0" * 64, params={}))


def test_a_bevel_alone_makes_far_levels_and_one_that_is_never_drawn_does_not():
    from greenware.levels.rules import level_count

    def asset(segments, count, *, lid="keep", shape=None):
        a = Asset("a")
        a.part(shape or bevel(box(1, 1, 1), .1, segments=segments), group="lid", material="wood")
        a.part(box(1, 1, 1), group="body", material="wood")
        a.levels(count=count, lid=lid)
        return a

    for segments in (1, 2, 3):
        assert level_count(record(asset(segments, 6))) == segments + 1
        assert level_count(record(asset(segments, 2))) == 2
    assert level_count(record(asset(3, 6, lid=drop(1)))) == 2
    assert level_count(record(asset(3, 6, shape=box(1, 1, 1)))) == 1
    inside = cut(bevel(box(1, 1, 1), .1, segments=2), box(.5, .5, 2))
    assert level_count(record(asset(0, 6, shape=inside))) == 3


# The same bytes everywhere ----------------------------------------------------------------------------------------

def fingerprint(shape, exact: bool) -> str:
    """Three levels of the drawn shape: its 32-bit floats bit for bit, or to the micrometre where the plain shape's own
    drawer takes sines and cosines."""
    digest = hashlib.sha256()
    for level in range(3):
        m = drawn(shape, level)
        for array in (m.positions, m.normals, m.uv0):
            held = np.asarray(array, "<f4")
            digest.update(held.tobytes() if exact else np.rint(held.astype(float) / 1e-6).astype("<i8").tobytes())
        digest.update(np.asarray(m.indices, "<u4").tobytes())
    return digest.hexdigest()[:16]


PINNED = {
    "box": (bevel(box(.4, .3, .2), .02, segments=3), True, "ac07c9646b56b9e5"),
    "square top, its corners alike": (bevel(box(.3, .3, .3), .02, edges="sides"), True, "e4017bdfecd9f53f"),
    "loft with an inward corner": (bevel(loft([ELL], .2), .01), True, "3afae312bb9eb9cf"),
    "octahedron": (bevel(mesh(OCTA, OCTA_FACES, crease_deg=30), .015), True, "4ed161c0bf053f5e"),
    "cylinder": (bevel(cylinder(.1, .3, axis="-y"), .02, edges="top", segments=3), False, "9c485069adf75ee9"),
    "twisted sweep": (bevel(sweep((.06, .06), [(0, 0, 0), (0, 0, .4)], twist=60), .008), False, "fd6792828826f1cb"),
}


@pytest.mark.parametrize("name", PINNED)
def test_the_bytes_are_the_same_on_every_machine(name):
    shape, exact, expected = PINNED[name]
    assert fingerprint(shape, exact) == expected


BLADE = np.array([(-1.6, 0, .8), (-.6, 1.5, -1.1), (.8, -.1, -1.1), (.1, -.4, -.1), (.2, -1.4, 2.4), (1.3, -.9, .7),
                  (1.8, -.9, 1), (.9, .2, -.1)])  # with edges as thin as a knife's
BLADE_FACES = np.array([(3, 0, 2), (4, 0, 3), (4, 1, 0), (1, 2, 0), (2, 5, 3), (2, 6, 5), (6, 2, 7), (5, 4, 3), (1, 4, 6),
                        (6, 4, 5), (2, 1, 7), (1, 6, 7)])
HINGED = np.vstack([CUBE, CUBE + .2])  # two cubes, sharing one corner


@pytest.mark.parametrize("shape,angle,said", [
    (mesh(BLADE, BLADE_FACES), 150, "each stands alone"),
    (mesh(HINGED, np.vstack([CUBE_FACES, CUBE_FACES + 8])), 30, "touch at one corner")])
def test_a_shape_the_bevel_cannot_cut_is_refused_plainly(shape, angle, said):
    with pytest.raises(Fault, match=said) as refused:
        drawn(bevel(shape, W, angle=angle))
    assert "then build again" in refused.value.next


# Edit ---------------------------------------------------------------------------------------------------------------

def test_edit_adds_changes_and_removes_a_bevel_and_puts_back_one_that_does_not_fit(workspace):
    _mark(workspace)
    program = re.sub(r"    a.targets.*\n", "", PROGRAM)
    path, plain = workspace / "programs" / "bevelled.gw.py", "box(0.4, 0.3, 0.2)"
    whole = f"bevel({plain}, p.w, segments=3)"
    for start, edits in ((program, [(whole, whole.replace("segments=3", "segments=1"), -112), (whole, plain, -144)]),
                         (program.replace(whole, plain), [(plain, whole, 144)])):
        path.write_text(start, encoding="utf-8")
        first = sdk("build", program="programs/bevelled.gw.py")
        base, count = first["source"], first["levels"][0]["triangles"]
        for old, new, more in edits:
            edited = _each_way("edit", lambda: path.write_text(start, encoding="utf-8"), program="programs/bevelled.gw.py",
                               base=base, replacements=[{"old": old, "new": new}])
            assert "error" not in edited, edited
            assert edited["source"] != base and edited["levels"][0]["triangles"] == count + more, edited["levels"]
    path.write_text(program, encoding="utf-8")
    base = sdk("build", program="programs/bevelled.gw.py")["source"]
    wide = sdk("edit", program="programs/bevelled.gw.py", base=base, replacements=[{"old": "p.w, seg", "new": "0.2, seg"}])
    assert wide["error"]["code"] == "BAD_GEOMETRY" and "was not kept" in wide["error"]["message"], wide
    assert path.read_text(encoding="utf-8") == program
    width = re.search(r"width=([0-9.]+)", wide["error"]["next"])[1]
    assert "error" not in sdk("edit", program="programs/bevelled.gw.py", base=base,
                              replacements=[{"old": "p.w, seg", "new": f"width={width}, seg"}])
