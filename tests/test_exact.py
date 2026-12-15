"""Exact edges use a solid tree until the requested far level is drawn."""
import hashlib
import json
from pathlib import Path
import re
import sys

import numpy as np
import pytest

from greenware import bevel, box, capsule, chamfer, cut, cylinder, fillet, intersect, join, sphere
from greenware.errors import Fault, GreenwareError
from greenware.record.schema import ShapeRecord
from test_bevel import drawn, sound, volume


BLOCK = box(.18, .12, .025)
HOLE = cylinder(.015, .05, at=(.015, 0, -.025))
OPEN = cut(BLOCK, HOLE)
PLATE = fillet(OPEN, .004, edges="top")
STEPS = {
    "box": fillet(BLOCK, .004),
    "flat": chamfer(BLOCK, .004),
    "plate": PLATE,
    "rim": chamfer(OPEN, .004),
    "through": fillet(OPEN, .004),
    "rotated": fillet(cylinder(.03, .12, axis="-x", at=(.06, 0, 0)), .006, edges="bottom"),
    "join": fillet(join(BLOCK, box(.04, .05, .05, at=(.03, 0, .02))), .002, edges="top"),
    "common": chamfer(intersect(BLOCK, cylinder(.07, .08, at=(0, 0, -.04))), .001, edges="top"),
    "nested": cut(fillet(BLOCK, .004, edges="sides"), HOLE),
}


def digest(a, dtype):
    return hashlib.sha256(a.astype(dtype).tobytes()).hexdigest()


@pytest.mark.parametrize("name", STEPS)
def test_exact_surface_and_outward_normals_survive_each_resolution(name):
    previous = None
    report = []
    for k in range(3):
        m = drawn(STEPS[name], k)
        sound(m)
        if previous is not None:
            assert m.triangles < previous or name in ("flat", "join")
        previous = m.triangles
        report.append({"triangles": m.triangles, "p": digest(m.positions, "<f4"), "n": digest(m.normals, "<f4"),
                       "uv": digest(m.uv0, "<f4"), "t": digest(m.indices, "<u4")})
    print("EXACT", name, json.dumps(report))


def test_radius_means_a_circular_arc_and_an_exact_hole_does_not_use_the_cylinder_sides():
    thin = cut(BLOCK, cylinder(.015, .05, sides=3, at=(.015, 0, -.025)))
    m = drawn(PLATE)
    assert np.array_equal(m.positions, drawn(fillet(thin, .004, edges="top")).positions)
    p = m.positions
    d = np.linalg.norm(p[:, :2] - (.015, 0), axis=1)
    circle = (d < .020) & (p[:, 2] >= .0085)
    assert circle.sum() > 20
    assert np.allclose(np.hypot(d[circle] - .019, p[circle, 2] - .0085), .004, atol=1.e-8)
    assert np.isclose(d.min(), .015)
    assert volume(m) < .18 * .12 * .025 - np.pi * .015**2 * .025


@pytest.mark.parametrize("op,setting", [(fillet, "radius"), (chamfer, "width")])
def test_the_proposed_width_actually_builds_at_every_resolution(op, setting):
    with pytest.raises(Fault, match="Largest tested") as refusal:
        drawn(op(BLOCK, .05))
    suggested = float(re.search(setting + r"=([0-9.e+-]+)", refusal.value.next)[1])
    assert .0124 < suggested <= .0125
    for k in range(3):
        sound(drawn(op(BLOCK, suggested), k))


def test_exact_inputs_are_checked_in_the_recipe_too():
    bad = PLATE.to_record()
    bad["params"]["exact"] = "unknown"
    with pytest.raises(ValueError, match="fillet or chamfer"):
        ShapeRecord.model_validate(bad)
    with pytest.raises(ValueError, match="plain box"):
        fillet(box(.3, .2, .1, radius=.03), .02)
    with pytest.raises(ValueError, match="angle"):
        chamfer(BLOCK, .01, angle=180)
    with pytest.raises(ValueError, match="radius"):
        fillet(BLOCK, True)
    with pytest.raises(Fault, match="no outward edges"):
        drawn(fillet(HOLE, .001, edges="sides"))


def test_the_optional_extension_is_never_needed_for_a_mesh(monkeypatch):
    monkeypatch.setitem(sys.modules, "OCP", None)
    sound(drawn(bevel(BLOCK, .003)))
    with pytest.raises(GreenwareError) as refused:
        drawn(PLATE)
    assert refused.value.code == "MISSING_PACKAGE" and "--extra solids" in refused.value.next


def test_a_round_cut_outside_a_flat_chamfer_keeps_all_requested_levels():
    from greenware import Asset
    from greenware.levels.rules import level_count
    from test_bevel import record

    flat = chamfer(BLOCK, .004)
    for shape, expected in [(flat, 1), (cut(flat, HOLE), 3)]:
        a = Asset("plate")
        a.part(shape, group="plate", material="steel")
        a.levels(3)
        assert level_count(record(a)) == expected
        counts = [drawn(shape, k).triangles for k in range(expected)]
        assert len(set(counts)) == expected


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), 1.e308])
def test_dimensions_and_offsets_are_checked_before_even_loading_the_kernel(monkeypatch, bad):
    from greenware.draw.kinds import draw_shape

    monkeypatch.setitem(sys.modules, "OCP", None)
    with pytest.raises(ValueError, match="finite"):
        fillet(box(.3, .2, .1, at=(0, bad, 0)), .01)
    shape = PLATE.to_record()
    shape["operands"][0]["operands"][0]["params"]["size"][0] = bad
    with pytest.raises(ValueError, match="finite|greater than"):
        draw_shape(shape)


def test_revising_a_record_leaves_the_reusable_parts_of_the_recipe_unchanged():
    source = box(.3, .2, .1, at=(1, 2, 3), turn=(0, 0, 90))
    record = fillet(source, .01).to_record()["operands"][0]
    record["params"]["size"][0] = .4
    record["at"][0] = 0
    record["turn"][2] = 0
    assert source.to_record() == box(.3, .2, .1, at=(1, 2, 3), turn=(0, 0, 90)).to_record()


def test_the_recommended_radius_survives_the_coarsest_game_mesh(monkeypatch):
    from greenware.draw import exact

    real = exact._triangles
    seen = []

    def checked(solid, level):
        seen.append(level)
        if level == 2 and seen.count(2) == 1:
            raise Fault("Collapsed at game precision.", "Make the cut smaller.")
        return real(solid, level)

    monkeypatch.setattr(exact, "_triangles", checked)
    with pytest.raises(Fault, match="Largest tested"):
        drawn(fillet(BLOCK, .06))
    assert seen.count(2) >= 2 and seen[-3:] == [0, 1, 2]
