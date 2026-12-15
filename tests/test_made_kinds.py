"""M0-11: made things (box, cylinder, loft) placed with on, at and turn, merged by material."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from greenware import box, cylinder, loft
from greenware.bundle.frame import from_gltf
from greenware.bundle.read import read_bundle
from greenware.draw.kinds import draw_shape, sides_for
from greenware.draw.mesh import place, rotation
from helpers.three_ways import sdk, three_ways

MADE = "programs/made.gw.py"


def _closed_and_outward(mesh) -> float:
    """The mesh's volume, after checking every triangle faces the way its normals say."""
    p, t = mesh.positions, mesh.indices.astype(int)
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    face = np.cross(b - a, c - a)
    assert np.all(np.einsum("ij,ij->i", face, mesh.normals[t].sum(axis=1)) > 0), "a triangle faces inward"
    assert np.allclose(np.linalg.norm(mesh.normals, axis=1), 1.0)
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


@pytest.mark.parametrize("axis", ["+x", "-x", "+y", "-y", "+z", "-z"])
def test_cylinder_grows_along_its_axis(axis):
    mesh = draw_shape(cylinder(0.05, 0.3, axis=axis).to_record())
    n = sides_for(0.05)
    assert _closed_and_outward(mesh) == pytest.approx(n / 2 * 0.05 ** 2 * math.sin(2 * math.pi / n) * 0.3)
    sign, i = (1 if axis[0] == "+" else -1), "xyz".index(axis[1])
    along = mesh.positions[:, i] * sign
    assert along.min() == pytest.approx(0) and along.max() == pytest.approx(0.3)
    side = np.abs(mesh.normals[:, i]) < 1e-9  # the round side: V runs foot (0) to tip (1)
    assert np.allclose(mesh.uv0[side, 1], along[side] / 0.3)
    assert mesh.uv0[side, 0].min() == pytest.approx(0) and mesh.uv0[side, 0].max() == pytest.approx(1)


def test_cylinder_sides_follow_the_radius():
    assert [sides_for(r) for r in (0.002, 0.011, 0.05, 0.5)] == [8, 12, 24, 72]
    for r in (0.011, 0.05, 0.2):
        n = sides_for(r)
        assert r * (1 - math.cos(math.pi / n)) <= 0.0005 + 1e-12  # no side strays more than 0.5 mm
    assert len(draw_shape(cylinder(0.05, 0.3, sides=6).to_record()).indices) == 6 * 2 + 2 * 4


def test_loft_between_rectangles():
    mesh = draw_shape(loft([(0.04, 0.07), (0.04, 0.14)], length=0.25, axis="+y").to_record())
    assert len(mesh.indices) == 12
    assert _closed_and_outward(mesh) == pytest.approx(0.25 * (0.04 * 0.07 + 0.04 * 0.14) / 2)
    lo, hi = mesh.positions.min(axis=0), mesh.positions.max(axis=0)
    assert np.allclose(lo, [-0.02, 0, -0.07]) and np.allclose(hi, [0.02, 0.25, 0.07])  # the outline's y is up


def test_loft_through_a_notched_outline():
    notch = [(0, 0), (0.1, 0), (0.1, 0.05), (0.05, 0.02), (0, 0.05)]
    mesh = draw_shape(loft([notch, notch, notch], length=0.2).to_record())
    assert _closed_and_outward(mesh) == pytest.approx(0.2 * 0.0035)


def test_bad_shapes_are_refused():
    with pytest.raises(ValueError, match="greater than 0"):
        cylinder(0, 1)
    with pytest.raises(ValueError, match="axis"):
        cylinder(1, 1, axis="up")
    with pytest.raises(ValueError, match="counter-clockwise"):
        loft([[(0, 0), (0, 1), (1, 0)]], length=1)
    with pytest.raises(ValueError, match="same number"):
        loft([(1, 1), [(0, 0), (1, 0), (0, 1)]], length=1)


def test_turn_and_on_land_in_the_parents_frame():
    # a part turned 90 degrees about Z, on a parent turned 90 degrees about X: its +X ends up along +Z
    m = place((0, 0, 1), (90, 0, 0)) @ place((0, 0, 0), (0, 0, 90))
    assert np.allclose(m[:3, :3] @ [1, 0, 0], [0, 0, 1])
    assert np.allclose(rotation((20, 0, 0)) @ [0, 0, 1], [0, -math.sin(math.radians(20)), math.cos(math.radians(20))])


def test_made_builds_alike_three_ways(workspace):
    r = three_ways("build", program=MADE)
    assert r["materials"] == ["metal", "wood", "roof"] and r["parts"] == 6
    b = read_bundle(workspace / r["bundle"])
    side = b.sidecar
    assert [p["group"] for p in side["parts"]] == ["receiver", "barrel", "stock", "grip", "pin", "sight"]
    assert [p.get("on") for p in side["parts"]] == [None, 0, 0, 0, 3, 0]
    _, prims = b.levels[0]
    assert [p.material for p in prims] == ["metal", "wood", "roof"]  # one mesh per material
    part = side["values"]["part"]
    ids = {p.material: set(np.rint(p.uv_sets[part["set"]][:, "xy".index(part["channel"])]).astype(int))
           for p in prims}
    assert ids == {"metal": {0, 1, 5}, "wood": {2, 3}, "roof": {4}}
    pos = from_gltf(np.concatenate([p.positions for p in prims]).astype(np.float64))
    # the muzzle: the receiver's front face (y = -0.15) plus the barrel's 0.51 m, along -Y
    assert pos[:, 1].min() == pytest.approx(-0.15 - 0.51, abs=1e-6)
    # the stock reaches 0.25 m back from the receiver's back face
    assert pos[:, 1].max() == pytest.approx(0.15 + 0.25, abs=1e-6)


@pytest.mark.engine
def test_made_lands_alike_in_all_five(workspace):
    from engines.common import keep
    from test_native_part_names import named_native_triangles

    built = sdk("build", program=MADE)
    result = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
    for e in result["engines"]:
        assert e["ok"], (e["engine"], e["mismatches"], e["error"])
        assert e["checks"]["unmatched"] == 0 and e["checks"]["facing"] == 1.0, e
        assert e["checks"]["part_names"] == 6
        assert named_native_triangles(json.loads(Path(e["receipt"]).read_bytes()))
    keep("M0-11", {"made.matrix.json": result, "made.matrix.png": Path(result["sheet"])})


def test_the_record_refuses_a_bad_made_shape(workspace):
    prog = workspace / "programs" / "bad.gw.py"
    prog.write_text(
        "from greenware import Asset\n"
        "from greenware.author.kinds import Shape\n\n\n"
        "def build(p):\n"
        "    a = Asset('bad')\n"
        "    a.part(Shape('cylinder', {'radius': 0.1, 'length': -1.0, 'axis': '+z'}), group='g', material='metal')\n"
        "    return a\n", encoding="utf-8")
    r = three_ways("build", program="programs/bad.gw.py")
    assert r["error"]["code"] == "BAD_RECORD" and "cylinder length" in r["error"]["message"]


def test_a_cylinder_is_closed_where_its_seam_meets():
    from test_cut import closed

    for axis in ("+x", "-y", "+z"):
        mesh = draw_shape(cylinder(0.05, 0.3, axis=axis).to_record())
        assert closed(mesh.positions, mesh.indices)
