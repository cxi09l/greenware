"""M2-04: every kind that draws a closed solid goes into a cut, join or intersect, and so does what one of them leaves.

The kinds come from the catalogue, each drawn by its own example there, so a new kind is in every table here."""
from __future__ import annotations

import hashlib
import itertools
import json
import math
import re
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

import greenware
from greenware import (
    bevel, box, capsule, cut, cylinder, geom, intersect, join, loft, mesh, revolve, ribbon, sphere, stem, sweep, tube,
)
from greenware.bundle.glb import to_glb_primitive, write_glb
from greenware.draw.kinds import _against_normals, draw_shape
from greenware.draw.mesh import place
from greenware.errors import Fault
from greenware.guide.catalog import _kind_entries, closed_kinds
from greenware.record.binary import BinaryReader, BinaryStore
from greenware.record.limits import LIMITS
from greenware.record.schema import KINDS, ShapeRecord
from helpers.three_ways import every_route, sdk
from test_bevel import merged_by_unreal
from test_profile_solids import closed, no_slivers, volume

OPS = (cut, join, intersect)
CUBE = np.array([(x, y, z) for x in (-.1, .1) for y in (-.1, .1) for z in (-.1, .1)])
CUBE_FACES = np.array([(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
                       (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)])
NAMES = {name: getattr(greenware, name) for name in (*KINDS, "ellipsoid", "geom")} | {
    "pos": CUBE, "idx": CUBE_FACES, "rgba": np.tile((1, .5, .2, 1), (8, 1))}
EXAMPLES = {e["name"]: eval(e["example"], NAMES) for e in _kind_entries()}
CLOSED = {name: shape for name, shape in EXAMPLES.items() if name in closed_kinds()}


def drawn(shape, level=0):
    store = BinaryStore()
    record = store.record_shape(shape)
    ShapeRecord.model_validate(record)
    _, blob = store.finish("shape")
    return draw_shape(record, level, binary=BinaryReader(blob) if blob else None)


def sound(m, *, at=(0, 0, 0)):
    m = m.transformed(place(at))
    m.positions = m.positions.astype(np.float32)
    assert closed(m) and no_slivers(m) and volume(m) > 0
    assert not len(_against_normals(m.positions, m.normals, m.indices))
    np.testing.assert_allclose(np.linalg.norm(m.normals, axis=1), 1, atol=1e-6)


def crossing(a, b):
    """`b`, turned, with a place on its surface at a place on a's: the two pass through each other there."""
    def middle(m):
        t = m.positions[m.indices.astype(int)]
        return t[np.argmax(np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1))].mean(axis=0)

    b = replace(b, at=None, turn=[13.0, 17.0, 23.0])
    return replace(b, at=(middle(drawn(a)) - middle(drawn(b))).tolist())


# The kinds --------------------------------------------------------------------------------------------------------

def test_the_catalogue_shows_every_kind_and_marks_the_ones_that_draw_closed():
    assert set(EXAMPLES) == set(KINDS)
    for name, shape in EXAMPLES.items():
        assert closed(drawn(shape)) == (name in closed_kinds()), name


RING = [(.1 * math.cos(a), .1 * math.sin(a), 0) for a in np.arange(12) * math.pi / 6]
ROUND_THE_HOLE = [(.05, 0), (.1, 0), (.1, .1), (.05, .1), (.05, 0)]
ARGUMENTS = {
    "a part turn": revolve([(0, 0), (.1, 0), (.1, .2), (0, .2)], angle=90),
    "a part turn off the axis": revolve([(.05, 0), (.1, .1), (.05, .2)], angle=120),
    "a ring": revolve(ROUND_THE_HOLE), "a part of a ring": revolve(ROUND_THE_HOLE, angle=200),
    "a closed sweep": sweep((.02, .03), RING, closed=True), "turned as it goes": sweep((.02, .02), RING, closed=True, twist=90),
    "a sweep to a point": sweep((.02, .03), [(0, 0, 0), (0, 0, .1), (0, .05, .2)], twist=90, scale=[1, .5, .2]),
    "a loft on a path": loft([(.1, .1), (.05, .08)], path=[(0, 0, 0), (0, .05, .2)], crease_deg=100),
    "a tube to a point": tube(.3, (.05, 0), bend=170), "a stem to a point": stem(.3, (.05, 0), sides=5, bend=60),
    "a ball of a box": box(.1, .1, .1, radius=.05), "a coarse ball": sphere(.1, rings=3, segments=4),
    "a two-sided mesh": mesh(CUBE, CUBE_FACES, two_sided=True),
}


@pytest.mark.parametrize("name", ARGUMENTS)
def test_no_argument_opens_a_closed_kind(name):
    for level in range(3):
        assert closed(drawn(ARGUMENTS[name], level))
        sound(drawn(join(ARGUMENTS[name], box(.02, .02, .5)), level))


def test_the_closed_kinds_are_the_ones_discover_names():
    entries = {e["name"]: e for e in greenware.discover(ids=["kind:cut", "kind:join", "kind:intersect"]).entries}
    for op in OPS:
        said = entries[op.__name__]["contract"]["operands"]
        assert all(re.search(rf"\b{name}\b", said) for name in closed_kinds()) and "ribbon" not in said


@pytest.mark.parametrize("first", CLOSED)
@pytest.mark.parametrize("second", CLOSED)
def test_every_pair_of_closed_kinds(first, second):
    a = CLOSED[first]
    b = crossing(a, CLOSED[second])
    made = {op.__name__: drawn(op(a, b)) for op in OPS}
    for m in (*made.values(), *(drawn(op(a, b), level) for op in OPS for level in (1, 2))):
        sound(m)
    va, vb, both = volume(drawn(a)), volume(drawn(b)), volume(made["intersect"])
    assert volume(made["cut"]) + both == pytest.approx(va, rel=1e-4)
    assert volume(made["join"]) + both == pytest.approx(va + vb, rel=1e-4)


def test_the_validator_takes_every_kinds_results(tmp_path):
    from conftest import validate_glbs

    made = []
    for name, shape in CLOSED.items():
        tool = crossing(shape, box(.1, .1, .1))
        prims = [to_glb_primitive(f"m{i}", m.positions, m.normals, m.uv0, {}, {}, m.indices, colors=m.colors)
                 for i, m in enumerate(drawn(x) for op in OPS for x in (op(shape, tool), op(tool, shape)))]
        made.append(tmp_path / f"{name}.glb")
        made[-1].write_bytes(write_glb(name, prims, {}))
    for report in validate_glbs(made):
        assert report["errors"] == 0 and report["warnings"] == 0, report


# Nests ------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("inner,middle,outer", list(itertools.product(OPS, repeat=3)))
def test_three_deep_either_side(inner, middle, outer):
    nest = middle(inner(box(.3, .25, .2), sphere(.14, at=(.05, .02, .03))), tube(.4, .06, bend=20, at=(.02, .01, -.2)))
    other = capsule(.07, .4, axis="+x", at=(-.2, .01, .02), turn=(0, 10, 5))
    for a, b in ((nest, other), (other, nest)):
        m = drawn(outer(a, b))
        sound(m)
        left = drawn(cut(a, b))
        assert volume(left) + volume(drawn(intersect(a, b))) == pytest.approx(volume(drawn(a)), rel=1e-5)


@pytest.mark.parametrize("kind", CLOSED)
def test_every_kind_three_deep(kind):
    shape = CLOSED[kind]
    for op in OPS:
        inside = op(shape, crossing(shape, box(.1, .1, .1)))
        nest = join(inside, crossing(inside, sphere(.05)))
        sound(drawn(cut(nest, crossing(nest, box(.05, .05, .5)))))


def test_each_nest_is_placed_by_its_own_at_and_turn():
    # An L of two bars, turned to run along Y, moved, and drilled where its long bar then is.
    ell = join(box(.4, .1, .1), box(.1, .1, .3, at=(.15, 0, .1)), at=(1, 0, 0), turn=(0, 0, 90))
    m = drawn(cut(ell, box(.04, .04, 1, at=(1, -.1, 0)), at=(0, 5, 0)))
    sound(m)
    np.testing.assert_allclose(m.positions.min(axis=0), (.95, 4.8, -.05), atol=1e-6)
    np.testing.assert_allclose(m.positions.max(axis=0), (1.05, 5.2, .25), atol=1e-6)
    assert volume(m) == pytest.approx(.4 * .1 * .1 + .1 * .1 * .2 - .04 * .04 * .1, rel=1e-5)


def test_a_nest_carries_each_meshs_values_and_colours_to_its_own_faces():
    red, blue = np.tile((1, 0, 0, 1), (8, 1)), np.tile((0, 0, 1, 1), (8, 1))
    worn = mesh(CUBE, CUBE_FACES, crease_deg=30, colors=red, values={"wear": np.full(8, .5)})
    wet = mesh(CUBE * .5, CUBE_FACES, crease_deg=30, colors=blue, values={"damp": np.full(8, .25)}, at=(0, 0, .1))
    for shape in (nest := cut(join(worn, box(.1, .1, .1, at=(.1, 0, 0))), wet), bevel(nest, .004)):
        m = drawn(shape)
        sound(m)
        lined = np.all(np.abs(m.positions[:, :2]) < .05 + 1e-6, axis=1) & (np.abs(m.positions[:, 2] - .05) < 1e-6)
        sides = (np.abs(m.positions[:, 1]) > .1 - 1e-6)
        assert lined.any() and sides.any() and set(m.values) == {"wear", "damp"}
        np.testing.assert_allclose(m.colors[lined], np.tile((0, 0, 1, 1), (lined.sum(), 1)), atol=1e-6)
        np.testing.assert_allclose(m.values["damp"][lined], .25, atol=1e-6)
        np.testing.assert_allclose(m.values["wear"][lined], 0, atol=1e-6)
        np.testing.assert_allclose(m.colors[sides], np.tile((1, 0, 0, 1), (sides.sum(), 1)), atol=1e-6)
        np.testing.assert_allclose(m.values["wear"][sides], .5, atol=1e-6)


def test_a_bevel_does_not_hide_the_shapes_inside_it_from_the_limits():
    many = join(*[box(.1, .1, .1, at=(.2 * i, 0, 0)) for i in range(LIMITS["boolean_shapes"])])
    with pytest.raises(ValueError, match=f"holds {LIMITS['boolean_shapes'] + 1} shapes"):
        cut(bevel(many, .01), box(1, 1, 1))
    deep = box(1, 1, 1)
    for _ in range(LIMITS["boolean_depth"]):
        deep = bevel(join(deep, box(1, 1, 1)), .01)
    with pytest.raises(ValueError, match="nested 17 deep"):
        join(deep, box(1, 1, 1))


# Shapes that line up ----------------------------------------------------------------------------------------------

TOUCHING = {
    "one face shared": (join(box(1, 1, 1), box(1, 1, 1, at=(1, 0, 0))), 2.0, 1),
    "part of a face shared": (join(box(1, 1, 1), box(.5, .5, 1, at=(.75, 0, 0))), 1.25, 1),
    "tops flush": (join(box(.3, .1, .1), box(.1, .3, .1, at=(.1, .1, 0))), .3 * .01 + .2 * .01, 1),
    "the same shape twice": (join(box(1, 1, 1), box(1, 1, 1)), 1.0, 1),
    "apart": (join(box(1, 1, 1), box(1, 1, 1, at=(3, 0, 0))), 2.0, 2),
    "corners touch": (join(box(1, 1, 1), box(1, 1, 1, at=(1, 1, 1))), 2.0, 2),
    "a nest of pieces": (cut(box(3, 1, 1), box(1, 2, 2), at=(0, 0, 2)), 2.0, 2),
    "a nest flush with its neighbour": (join(cut(box(1, 1, 1), box(.5, 2, .5)), box(1, 1, 1, at=(0, 0, 1))), 1.75, 1),
    "a mesh flush with a box": (join(box(.3, .25, .2), mesh(CUBE, CUBE_FACES, crease_deg=30, at=(.1, .1, 0))),
                                .015 + .008 - .15 * .125 * .2, 1),
}


@pytest.mark.parametrize("name", TOUCHING)
def test_shapes_that_touch_or_share_a_face(name):
    import manifold3d as m3

    from greenware.draw.solids import to_manifold

    shape, size, pieces = TOUCHING[name]
    m = drawn(shape)
    sound(m)
    sound(m, at=(3, -2, 5))
    assert volume(m) == pytest.approx(size, rel=1e-5)
    parts = to_manifold(m).decompose()
    assert len(parts) == pieces and all(p.status() == m3.Error.NoError for p in parts)


# Each of these lines up so that the solid's corners fall a hair apart: it was refused, or opened away from the origin.
HAIR = {
    "a hole through a ball's poles": cut(sphere(.08), cylinder(.025, .3, at=(0, 0, -.15))),
    "two balls along a diagonal": join(sphere(.14), sphere(.14, at=(.1, .1, 0))),
    "a ball in a rod's wall": cut(cylinder(.1, .3, at=(0, 0, -.15)), sphere(.14, at=(.05, .05, .05))),
    "a rounded box and a bevelled one": cut(box(.3, .25, .2, radius=.04), bevel(box(.3, .25, .2), .02, at=(.1, 0, 0))),
    "a cube in a rod": cut(cylinder(.1, .3, at=(0, 0, -.15)), mesh(CUBE, CUBE_FACES, crease_deg=30, at=(.1, 0, 0))),
}


@pytest.mark.parametrize("name", HAIR)
def test_corners_a_hair_apart_are_one(name):
    m = drawn(HAIR[name])
    sound(m)
    sound(m, at=(3, -2, 5))


# Refusals, followed -----------------------------------------------------------------------------------------------

RIBBONS = [ribbon(.14, .05), ribbon(.3, .2, profile=[0, 1, .5, 0], bend=-40, at=(1, 2, 3), turn=(0, 0, 20)),
           ribbon(.2, .03, bend=100), ribbon(2, .001)]


@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("blade", RIBBONS)
def test_an_open_kind_is_refused_with_the_closed_shape_to_write_instead(op, blade):
    for make in (lambda: op(box(1, 1, 1), blade), lambda: op(blade, box(1, 1, 1)),
                 lambda: ShapeRecord.model_validate({"kind": op.__name__, "params": {}, "operands": [
                     box(1, 1, 1).to_record(), blade.to_record()]})):
        with pytest.raises(ValueError, match=f"{op.__name__} takes closed shapes only, and a ribbon is an open sheet") as e:
            make()
    with pytest.raises(Fault) as refused:
        join(box(1, 1, 1), op(box(1, 1, 1), blade))
    written = re.match(r"write (loft\(.*\)) in place of that ribbon, ", refused.value.next)[1]
    closed_blade = eval(written, {"loft": loft})
    m, sheet = drawn(closed_blade), drawn(blade)
    sound(m)
    reach = np.abs(sheet.positions - (blade.at or 0)).max()
    assert np.abs(m.positions.min(axis=0) - sheet.positions.min(axis=0)).max() < .1 * reach  # it lies where the ribbon did
    assert np.abs(m.positions.max(axis=0) - sheet.positions.max(axis=0)).max() < .1 * reach
    sound(drawn(join(box(1, 1, 1), closed_blade)))


def test_the_loft_in_place_of_a_ribbon_is_where_the_ribbon_was():
    with pytest.raises(Fault) as refused:
        cut(box(1, 1, 1), ribbon(.14, .05, at=(12.3456, -103.7891, .004321), turn=(0, 0, 33.33333)))
    assert "at=(12.3456, -103.7891, 0.004321), turn=(0, 0, 33.33333)" in refused.value.next


def test_a_small_result_far_from_its_parts_origin_is_not_nothing():
    m = drawn(intersect(box(.001, .001, .001, at=(1000, 0, 0)), box(1, 1, 1, at=(1000, 0, 0))))
    assert len(m.indices) == 12


def test_a_kind_the_catalogue_does_not_mark_is_refused_too(monkeypatch):
    monkeypatch.setattr("greenware.guide.catalog.closed_kinds", lambda: frozenset({"box"}))
    with pytest.raises(Fault, match="a sphere is an open sheet") as refused:
        cut(box(1, 1, 1), sphere(.2))
    assert refused.value.next == "leave that sphere out of the cut; then build again"


def test_a_fault_inside_a_nest_names_each_shape_on_the_way():
    sheet = mesh(CUBE, CUBE_FACES[:-1])
    for shape, way in ((join(box(1, 1, 1), sheet), "shape 2 of the join, a mesh: the shape is not closed"),
                       (cut(box(1, 1, 1), join(box(.5, .5, .5), intersect(sheet, box(1, 1, 1)))),
                        "shape 2 of the cut, a join: shape 2 of the join, an intersect: shape 1 of the intersect, a mesh: "
                        "the shape is not closed")):
        with pytest.raises(Fault) as refused:
            drawn(shape)
        assert str(refused.value).startswith(way) and "fill the holes" in refused.value.next
    sound(drawn(cut(box(1, 1, 1), join(box(.5, .5, .5), intersect(mesh(CUBE, CUBE_FACES), box(1, 1, 1))))))  # filled


NOTHING = [
    (lambda tool: cut(box(.1, .1, .1), tool), box(1, 1, 1), box(.05, .05, .05, at=(.05, 0, 0)),
     "make the shapes it takes away smaller"),
    (lambda other: intersect(box(.1, .1, .1), other), box(.1, .1, .1, at=(1, 0, 0)), box(.1, .1, .1, at=(.05, 0, 0)),
     "until all of them overlap"),
    (lambda other: intersect(box(.1, .1, .1), other), box(.1, .1, .1, at=(.1, 0, 0)), box(.1, .1, .1, at=(.05, 0, 0)),
     "until all of them overlap"),  # they only touch
]


@pytest.mark.parametrize("make,wrong,right,step", NOTHING)
def test_a_result_of_nothing_is_refused_and_the_step_builds(make, wrong, right, step):
    for wrap in (lambda s: s, lambda s: join(box(.01, .01, .01, at=(0, 0, 3)), s)):
        with pytest.raises(Fault, match="left nothing") as refused:
            drawn(wrap(make(wrong)))
        assert step in refused.value.next
        sound(drawn(wrap(make(right))))


@pytest.mark.parametrize("make", [
    # A mesh's corners are held in 32 bits, so the rod and the cube lie a billionth of a metre apart.
    lambda d: join(mesh(CUBE, CUBE_FACES, crease_deg=30, at=(.1, 0, .25)), cylinder(.03, .4, at=(-.03 + d, 0, .1))),
    lambda d: join(box(1, 1, 1), box(1, 1, 1, at=(1 + d, 1, 0))),
    lambda d: cut(box(2, 2, 1), box(1, 1, 2, at=(.5 + d, -.5, 0)), box(1, 1, 2, at=(-.5, .5, 0))),
    lambda d: cut(box(.3, .3, .1), cylinder(.1, .2, sides=4, at=(.05 + d, 0, -.1))),
])
def test_pieces_that_meet_along_an_edge_are_refused_and_the_step_builds(make):
    with pytest.raises(Fault, match="along an edge") as refused:
        drawn(make(0))
    assert refused.value.next.startswith("move one of the shapes that meet there 0.001 m across that edge")
    for moved in (.001, -.001):
        sound(drawn(make(moved)))
        sound(drawn(make(moved)), at=(3, -2, 5))


# A bevel over a result --------------------------------------------------------------------------------------------

CUP = cut(cylinder(.06, .1), cylinder(.05, .1, at=(0, 0, .01)))
EVERYDAY = {
    "a hole": cut(box(.3, .2, .1), cylinder(.04, .2, at=(.03, .01, -.1))),
    "a pocket": cut(box(.3, .2, .1), box(.2, .1, .08, at=(0, 0, .03))),
    "a slot": cut(box(.3, .2, .1), box(.1, .3, .05, at=(.05, 0, .04))),
    "a boss": join(box(.3, .2, .05), cylinder(.04, .1)),
    "a window": cut(box(1, .1, 1), box(.4, 1, .4), cylinder(.1, 1, axis="+y", at=(.35, -.5, .35))),
    "a cross hole": cut(cylinder(.06, .3), cylinder(.03, .3, axis="+x", at=(-.15, 0, .15))),
    "a flat on a rod": cut(cylinder(.06, .3), box(.2, .2, .2, at=(.13, 0, .3))),
    "a bowl": cut(box(.3, .3, .1), sphere(.1, at=(0, 0, .06))),
    "a cup": CUP,
    "a bead": cut(sphere(.08), cylinder(.025, .3, at=(0, 0, -.15))),
    "pipes": cut(join(cylinder(.05, .4, axis="+x", at=(-.2, 0, 0)), cylinder(.04, .2)), cylinder(.03, .5)),
    "a cone's side": cut(revolve([(0, 0), (.1, 0), (0, .2)]), box(.3, .3, .3, at=(.19, 0, .1))),
    "a lens": intersect(sphere(.1, at=(0, 0, .05)), sphere(.1, at=(0, 0, -.05))),
    "a gear": cut(cylinder(.12, .03), *[box(.03, .015, .1, at=(.12 * math.cos(a), .12 * math.sin(a), 0),
                                           turn=(0, 0, math.degrees(a))) for a in np.arange(12) * math.pi / 6]),
    "a bevelled block, cut": cut(bevel(box(.3, .2, .1), .01, segments=1), cylinder(.04, .2, at=(0, 0, -.1))),
    "a bore through a slot": cut(join(box(.5, .3, .2), loft([(.3, .2), (.15, .1)], .2)), join(
        cylinder(.03, 1, axis="+x", at=(-.5, .02, 0)), box(.1, 1, .05), at=(0, 0, -.03))),
    "three deep": cut(join(cut(box(.3, .2, .1), box(.1, .1, .2)), box(.1, .1, .2, at=(0, 0, .02))), box(.02, 1, .02)),
}


@pytest.mark.parametrize("segments", (1, 3))
@pytest.mark.parametrize("name", EVERYDAY)
def test_a_bevel_over_a_result_is_closed_and_cuts_its_edges(name, segments):
    shape = EVERYDAY[name]
    part = bevel(shape, .004, segments=segments)
    for level in range(segments + 1):
        m, plain = drawn(part, level), drawn(shape, level)
        sound(m)
        sound(m, at=(3, -2, 5))
        if level == segments:  # the bevel has gone
            np.testing.assert_array_equal(m.positions, plain.positions)
            np.testing.assert_array_equal(m.indices, plain.indices)
        else:
            assert len(m.indices) > len(plain.indices) and volume(m) < volume(plain) and not merged_by_unreal(m)
            assert np.all(m.positions.min(axis=0) >= plain.positions.min(axis=0) - 1e-6)
            assert np.all(m.positions.max(axis=0) <= plain.positions.max(axis=0) + 1e-6)


def test_the_rim_a_cut_made_is_bevelled_by_the_width():
    for edges, wider in ("all", True), ("top", True), ("bottom", False), ("sides", False):
        m = drawn(bevel(EVERYDAY["a hole"], .004, edges=edges, segments=1))
        top = m.positions[np.isclose(m.positions[:, 2], .05)]
        rim = np.linalg.norm(top[:, :2] - (.03, .01), axis=1).min()
        assert rim == pytest.approx(.044 if wider else .04, abs=2e-4), edges
    inner = drawn(cut(bevel(box(.3, .2, .1), .004), cylinder(.04, .2, at=(.03, .01, -.1))))
    top = inner.positions[np.isclose(inner.positions[:, 2], .05)]
    assert np.linalg.norm(top[:, :2] - (.03, .01), axis=1).min() == pytest.approx(.04, abs=2e-4)  # the cut's own stays


@pytest.mark.parametrize("name", ["a cup", "a hole", "pipes"])
def test_a_width_too_large_names_one_that_builds(name):
    with pytest.raises(Fault, match=r"does not fit this \w+'s edges; the largest that fits is ") as refused:
        drawn(bevel(EVERYDAY[name], .06))
    width = float(re.search(r"write width=([0-9.e-]+) in this bevel, then build again$", refused.value.next)[1])
    assert width > .003
    sound(drawn(bevel(EVERYDAY[name], width)))


MUG = join(cut(cylinder(.04, .1), cylinder(.036, .1, at=(0, 0, .005))), sweep(
    geom.profile_circle(.006, sides=12), [(.037, 0, .02), (.065, 0, .03), (.07, 0, .05), (.065, 0, .07), (.037, 0, .08)],
    crease_deg=45))
TILTED = join(box(.3, .2, .1), box(.3, .2, .1, turn=(0, 20, 30), at=(.1, .05, .04)))
TEE = cut(cylinder(.06, .3), cylinder(.058, .3, axis="+x", at=(-.15, 0, .15)))
BALLS = cut(sphere(.1), sphere(.09, at=(.05, .02, .03)))  # with no edge to bevel but the cut's own


@pytest.mark.parametrize("shape,width,better", [
    (MUG, .002, True), (TILTED, .008, True), (TEE, .005, True), (BALLS, .004, False),
    (TILTED, .005, False)])  # more than half of it fits the whole
def test_a_refused_bevel_goes_round_the_shapes_inside_where_they_take_it(shape, width, better):
    with pytest.raises(Fault, match="does not fit") as refused:
        drawn(bevel(shape, width))
    said = re.match(r"put this bevel round (each shape|shapes? ([0-9, and]+)) of this (\w+), inside it"
                    r"(?:, with width=([0-9.e-]+))?( \(the cut's own edges then stay sharp\))?"
                    r", or write width=([0-9.e-]+) in this bevel, then build again$", refused.value.next)
    if not better:
        assert said is None and "inside it" not in refused.value.next
        return
    assert said[3] == shape.kind and bool(said[5]) == (shape.kind == "cut")
    fits = float(said[6])
    assert fits < width / 2
    chosen = range(len(shape.operands)) if said[1] == "each shape" else [int(n) - 1 for n in re.findall(r"\d+", said[2])]
    inside = [bevel(o, float(said[4] or width)) if i in chosen else o for i, o in enumerate(shape.operands)]
    m, narrow = drawn(replace(shape, operands=tuple(inside))), drawn(bevel(shape, fits))
    sound(m)
    sound(narrow)
    assert volume(m) < volume(drawn(shape)) and float(said[4] or width) > fits


def test_a_bevelled_result_goes_into_another():
    ring = bevel(CUP, .002)
    for op in OPS:
        m = drawn(op(ring, box(.02, 1, 1)))
        sound(m)
    sound(drawn(bevel(cut(ring, box(.02, 1, .02, at=(0, 0, .1))), .001)))


# Far levels -------------------------------------------------------------------------------------------------------

def test_a_result_is_drawn_from_its_shapes_at_each_far_level():
    nest = cut(join(sphere(.2), tube(.4, .06)), cylinder(.03, 1, axis="+x", at=(-.5, 0, 0)))
    counts = []
    for level in range(4):
        m = drawn(nest, level)
        sound(m)
        counts.append(len(m.indices))
    assert counts == sorted(counts, reverse=True) and counts[3] < counts[0] / 3, counts


def test_a_bevel_too_wide_for_a_coarse_far_level_is_narrower_there():
    # At level 1 the cup's wall is drawn with fewer sides, and is too thin for a bevel that fits it up close.
    thin = cut(cylinder(.06, .1), cylinder(.0575, .1, at=(0, 0, .01)))
    sizes = []
    for level in range(4):
        m = drawn(bevel(thin, .001, segments=3), level)
        sound(m)
        sizes.append(len(m.indices) - len(drawn(thin, level).indices))
    assert sizes[0] > sizes[1] > sizes[2] > sizes[3] == 0, sizes


def test_a_bevel_is_never_wider_at_a_far_level_than_at_the_one_before():
    # A level drawn alone takes 3, 1.5 and 3 mm of this grip.
    grip = cut(capsule(.03, .2), box(.1, .1, .3, at=(.07, 0, .1)), box(.1, .1, .3, at=(-.07, 0, .1)))
    wide, narrow = (bevel(grip, width, segments=3) for width in (.003, .0015))
    assert len(drawn(wide).indices) > len(drawn(grip).indices)
    for level in 1, 2:
        np.testing.assert_array_equal(drawn(wide, level).positions, drawn(narrow, level).positions)


def test_a_far_level_that_cannot_be_drawn_says_which(workspace):
    # The chip reaches the rod's rim at full detail, and not where a far level draws the rod with fewer sides.
    Path("programs/chip.gw.py").write_text(
        "import math\n\nfrom greenware import Asset, box, cylinder, drop, intersect\n\n\n"
        "def build(p):\n"
        "    a = Asset('chip')\n"
        "    x, y = (.0998 * f(math.radians(10)) for f in (math.cos, math.sin))\n"
        "    a.part(intersect(cylinder(.1, .1), box(.0004, .0004, .05, at=(x, y, .05))), group='chip', material='stone')\n"
        "    a.part(box(1, 1, 1), group='near', material='stone')\n"
        "    a.levels(count=2, near=drop(1))\n"
        "    return a\n", encoding="utf-8")
    error = every_route("build", program="programs/chip.gw.py")["error"]
    assert error["code"] == "BAD_GEOMETRY"
    assert error["message"].startswith("part 0 (chip) cannot be drawn at far level 1: intersect left nothing")


# Through every route ----------------------------------------------------------------------------------------------

PROGRAM = """from greenware import Asset, bevel, box, cut, cylinder, hinge, intersect, join, sphere, stem, tube


def build(p):
    a = Asset("nested")
    block = join(box(0.4, 0.3, 0.2), tube(0.3, 0.05, at=(0, 0, 0)))
    holes = join(cylinder(0.03, 1, axis="+x", at=(-0.5, 0, 0)), box(0.1, 1, 0.05))
    case = a.part(bevel(cut(block, holes), 0.004), group="case", material="metal", at=(0, 0, 0.1))
    lid = a.part(cut(intersect(box(0.2, 0.2, 0.05), sphere(0.12)), stem(0.2, 0.02, sides=6, at=(0, 0, -0.1))),
                 group="lid", material="wood", on=case, at=(0, 0, 0.35), key="cap", moves=hinge("x", (0, 60)))
    a.attach("grip", on=lid, at=(0, 0, 0.03))
    a.collision(groups=["case"], shape="hull")
    a.levels(count=3)
    a.targets(triangles={0: 1600, 1: 900, 2: 500}, closed=["case", "lid"])
    return a
"""


def test_a_nest_builds_alike_on_all_three_routes(workspace):
    from conftest import validate_glbs
    from greenware.bundle.read import read_bundle

    (workspace / "programs" / "nested.gw.py").write_text(PROGRAM, encoding="utf-8")
    built = every_route("build", program="programs/nested.gw.py")
    assert "error" not in built, built
    assert not built["warnings"], built["warnings"]
    assert all(row["passed"] for row in built["measures"]["targets"]), built["measures"]["targets"]
    side = json.loads((Path(built["bundle"]) / "nested.gw.json").read_text(encoding="utf-8"))
    assert side["joints"][0]["key"] == side["attachments"][0]["key"] == "cap"
    counts = [level["triangles"] for level in side["levels"]]
    assert len(counts) == 3 and counts == sorted(counts, reverse=True), counts
    hull, = side["gameplay"]["collision"]
    points = np.asarray(hull["points"])
    assert hull["shape"] == "hull" and len(points) <= LIMITS["hull_points"]
    lo, hi = read_bundle(Path(built["bundle"])).bounds()
    assert np.all(points.min(axis=0) >= lo - .01) and np.all(points.max(axis=0) <= hi + .01)
    for report in validate_glbs(sorted((workspace / built["bundle"]).glob("*.glb"))):
        assert report["errors"] == 0 and report["warnings"] == 0, report
    assert sdk("check", bundle=built["bundle"])["ok"]


def test_an_open_kind_is_refused_on_all_three_routes_and_the_step_builds(workspace):
    program = workspace / "programs" / "nested.gw.py"
    program.write_text(PROGRAM.replace("sphere(0.12))", "ribbon(0.1, 0.1, at=(0, 0, -0.05)))")
                       .replace("sphere, stem", "loft, ribbon, stem"), encoding="utf-8")
    error = every_route("build", program="programs/nested.gw.py")["error"]
    assert error["code"] == "PROGRAM_FAILED" and "intersect takes closed shapes only" in error["message"]
    assert "line 9" in error["message"], error
    written = re.match(r"write (loft\(.*\)) in place of that ribbon", error["next"])[1]
    program.write_text(program.read_text(encoding="utf-8").replace("ribbon(0.1, 0.1, at=(0, 0, -0.05))", written)
                       .replace("0: 1600", "0: 2600"), encoding="utf-8")
    built = sdk("build", program="programs/nested.gw.py")
    assert "error" not in built, built


def test_a_boolean_rides_on_a_bone_and_stays_closed(workspace):
    (workspace / "programs" / "arm.gw.py").write_text(
        "from greenware import Asset, bevel, box, cut, cylinder, join, tube\n\n\n"
        "def build(p):\n"
        "    a = Asset('arm')\n"
        "    upper = a.bone('upper', length=0.3)\n"
        "    lower = a.bone('lower', on=upper, length=0.3)\n"
        "    a.part(join(tube(0.32, 0.05), box(0.12, 0.12, 0.05, at=(0, 0, 0.15))), group='upper', material='metal', on=upper)\n"
        "    a.part(bevel(cut(box(0.1, 0.1, 0.3, at=(0, 0, 0.15)), cylinder(0.02, 1, axis='+x', at=(-0.5, 0, 0.2))), 0.004),\n"
        "           group='lower', material='metal', on=lower)\n"
        "    a.targets(closed=['upper', 'lower'])\n"
        "    return a\n", encoding="utf-8")
    built = sdk("build", program="programs/arm.gw.py")
    assert "error" not in built, built
    assert all(row["passed"] for row in built["measures"]["targets"])


def test_bevel_takes_every_boolean_and_the_record_agrees():
    for op in OPS:
        shape = bevel(op(box(1, 1, 1), box(.5, .5, .5, at=(.5, .5, .5))), .01)
        ShapeRecord.model_validate(shape.to_record())
        sound(drawn(shape))
    with pytest.raises(ValueError, match="not a sphere"):
        bevel(sphere(1), .1)


# The same bytes everywhere ----------------------------------------------------------------------------------------

def fingerprint(shape, exact: bool) -> str:
    """Three levels of the drawn shape: its 32-bit floats bit for bit, or to the micrometre where a drawer takes sines."""
    digest = hashlib.sha256()
    for level in range(3):
        m = drawn(shape, level)
        for array in (m.positions, m.normals, m.uv0):
            held = np.asarray(array, "<f4")
            digest.update(held.tobytes() if exact else np.rint(held.astype(float) / 1e-6).astype("<i8").tobytes())
        digest.update(np.asarray(m.indices, "<u4").tobytes())
    return digest.hexdigest()[:16]


PINNED = {
    "boxes, three deep": (EVERYDAY["three deep"], True, "3b796b12e8d74215"),
    "the same, bevelled": (bevel(EVERYDAY["three deep"], .004), True, "c9bed56fb99ef39a"),
    "a hole, bevelled": (bevel(EVERYDAY["a hole"], .004, segments=3), False, "58da5c5b52515e28"),
    "a cup, bevelled": (bevel(CUP, .004), False, "e1dd7a42143b663f"),
    "a hole through a ball": (HAIR["a hole through a ball's poles"], False, "f9ee87335fa3910d"),
    "a stem and a tube": (cut(tube(.4, (.06, .04)), stem(.3, .02, sides=4, at=(0, 0, .2))), False, "f0e76db2d8238b1d"),
}


@pytest.mark.parametrize("name", PINNED)
def test_the_bytes_are_the_same_on_every_machine(name):
    shape, exact, expected = PINNED[name]
    assert fingerprint(shape, exact) == expected
