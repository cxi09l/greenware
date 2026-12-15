"""M0-12: cut through manifold3d: the result is closed, and openings reach every engine."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from greenware import box, cut, cylinder
from greenware.bundle.frame import from_gltf
from greenware.bundle.read import read_bundle
from greenware.draw.kinds import draw_shape, sides_for
from helpers.three_ways import sdk, three_ways

PORT = "programs/port.gw.py"


def closed(positions: np.ndarray, indices: np.ndarray) -> bool:
    """Every edge, with corners joined by position, is used once each way: a closed, consistently wound
    surface."""
    _, ids = np.unique(np.asarray(positions, np.float32), axis=0, return_inverse=True)
    t = ids.ravel()[np.asarray(indices, int)]
    edges = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    forward = {tuple(e) for e in edges}
    return len(forward) == len(edges) and all((b, a) in forward for a, b in forward)


def volume(mesh) -> float:
    p, t = mesh.positions, mesh.indices.astype(int)
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def faces_out(mesh) -> bool:
    p, t = mesh.positions, mesh.indices.astype(int)
    face = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
    return bool(np.all(np.einsum("ij,ij->i", face, mesh.normals[t].sum(axis=1)) > 0))


def test_a_cut_is_closed_and_takes_away_what_it_should():
    block = box(0.30, 0.20, 0.15)
    port = cylinder(radius=0.04, length=0.3, axis="+y", at=(-0.06, -0.15, 0))
    mesh = draw_shape(cut(block, port).to_record())
    assert closed(mesh.positions, mesh.indices) and faces_out(mesh)
    n = sides_for(0.04)
    hole = n / 2 * 0.04 ** 2 * math.sin(2 * math.pi / n) * 0.20
    assert volume(mesh) == pytest.approx(0.30 * 0.20 * 0.15 - hole, rel=1e-5)
    p, t = mesh.positions, mesh.indices.astype(int)
    area = np.linalg.norm(np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]), axis=1)
    assert area.min() > 1e-10, "no zero-area triangles after float32"


def test_the_opening_is_lined_with_inward_faces():
    mesh = draw_shape(cut(box(0.3, 0.2, 0.15), cylinder(0.04, 0.3, axis="+y", at=(0, -0.15, 0))).to_record())
    radial = np.hypot(mesh.positions[:, 0], mesh.positions[:, 2])
    # the lining's vertices sit on the hole's rim, front and back, with normals across the hole
    lining = np.isclose(radial, 0.04, atol=1e-4) & (np.abs(mesh.normals[:, 1]) < 0.5)
    assert lining.sum() >= 2 * sides_for(0.04)  # a vertex per side, on each rim
    # the hole's lining faces toward the axis, into the opening
    toward_axis = -np.column_stack([mesh.positions[lining, 0], mesh.positions[lining, 2]]) / 0.04
    assert np.all(np.einsum("ij,ij->i", toward_axis, mesh.normals[lining][:, [0, 2]]) > 0.9)


def test_a_cut_that_misses_changes_nothing():
    block = box(0.3, 0.2, 0.15)
    mesh = draw_shape(cut(block, box(0.1, 0.1, 0.1, at=(1, 0, 0))).to_record())
    assert volume(mesh) == pytest.approx(0.3 * 0.2 * 0.15, rel=1e-6) and len(mesh.indices) == 12


def test_a_cut_is_the_same_each_time():
    shape = cut(box(0.3, 0.2, 0.15), cylinder(0.04, 0.3, axis="+y", at=(-0.06, -0.15, 0))).to_record()
    a, b = draw_shape(shape), draw_shape(shape)
    assert np.array_equal(a.positions, b.positions) and np.array_equal(a.indices, b.indices)


def test_a_cut_that_takes_everything_names_the_part(workspace):
    (workspace / "programs" / "gone.gw.py").write_text(
        "from greenware import Asset, box, cut\n\n\n"
        "def build(p):\n"
        "    a = Asset('gone')\n"
        "    a.part(box(1, 1, 1), group='base', material='stone')\n"
        "    a.part(cut(box(0.1, 0.1, 0.1), box(1, 1, 1)), group='lid', material='stone')\n"
        "    return a\n", encoding="utf-8")
    r = three_ways("build", program="programs/gone.gw.py")
    assert r["error"]["code"] == "BAD_GEOMETRY" and "part 1 (lid)" in r["error"]["message"]


def test_only_cut_holds_shapes():
    with pytest.raises(ValueError, match="at least one"):
        cut(box(1, 1, 1))


def test_port_builds_alike_three_ways(workspace):
    r = three_ways("build", program=PORT)
    b = read_bundle(workspace / r["bundle"])
    (prim,) = b.levels[0][1]
    assert closed(prim.positions, prim.indices)
    lo, hi = b.bounds()
    assert np.allclose(lo, [-0.15, -0.10, 0.0], atol=1e-6) and np.allclose(hi, [0.15, 0.10, 0.15], atol=1e-6)
    record = (workspace / r["bundle"] / "port.parts.json").read_text(encoding="utf-8")
    assert '"kind": "cut"' in record and '"kind": "cylinder"' in record


@pytest.mark.engine
def test_port_lands_alike_in_all_five(workspace):
    from engines.common import keep

    built = sdk("build", program=PORT)
    result = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
    for e in result["engines"]:
        assert e["ok"], (e["engine"], e["mismatches"], e["error"])
        assert e["checks"]["unmatched"] == 0 and e["checks"]["facing"] == 1.0, e
    keep("M0-12", {"port.matrix.json": result, "port.matrix.png": Path(result["sheet"]),
                   "port.build.json": built})
