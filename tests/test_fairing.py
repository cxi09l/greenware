"""Free-form editing happens before painting and unwrapping."""
import hashlib
import shutil
import sys
from importlib.util import find_spec
from pathlib import Path

import numpy as np
import pytest

from conftest import validate_glbs
from greenware import geom
from greenware.errors import GreenwareError
from helpers.three_ways import three_ways

needs_igl = pytest.mark.skipif(find_spec("igl") is None, reason="fairing needs the optional extra 'skin'")
# A lopsided octahedron with no seam down the middle.
P = np.array([[1.03, 0, 0], [0, .98, 0], [-1., 0, 0], [0, -1.02, 0], [0, 0, 1.3], [0, 0, -.9]])
F = np.array([[j, (j+1) % 4, 4] for j in range(4)] + [[(j+1) % 4, j, 5] for j in range(4)])


def mean_edge(p, f):
    triangles = p[f]
    return np.linalg.norm(triangles - np.roll(triangles, 1, axis=1), axis=2).mean()


def assert_closed(p, f):
    edges = [(a, b) for a, b in zip(f.flat, f[:, [1, 2, 0]].flat)]
    assert len(set(edges)) == len(edges)
    assert set(edges) == {(b, a) for a, b in edges}
    assert len(p) - len(edges) // 2 + len(f) == 2
    a, b, c = p[f].transpose(1, 0, 2)
    assert np.sum(a * np.cross(b, c)) > 0


@needs_igl
def test_smoothing_is_a_measured_move_and_takes_no_ownership():
    before = P.copy()
    p, f = geom.smooth_mesh(P, F, amount=.25)
    np.testing.assert_allclose(p[4], .75 * P[4] + .25 * P[:4].mean(axis=0))
    assert not np.shares_memory(p, P) and not np.shares_memory(f, F)
    assert np.array_equal(F, f) and np.array_equal(before, P)
    assert_closed(p, f)
    p2, f2 = geom.smooth_mesh(P, F, amount=.25, iterations=2)
    np.testing.assert_allclose(p2, geom.smooth_mesh(p, f, amount=.25)[0])
    assert_closed(p2, f2)


@needs_igl
def test_refine_and_coarsen_reach_the_mean_in_metres():
    p, f = geom.remesh(P, F, edge=.22)
    assert len(f) > len(F)
    assert mean_edge(p, f) == pytest.approx(.22, rel=.10)
    assert_closed(p, f)
    a, b = geom.remesh(p, f, edge=.39)
    assert len(b) < len(f)
    assert mean_edge(a, b) == pytest.approx(.39, rel=.10)
    assert_closed(a, b)
    assert all(np.array_equal(x, y) for x, y in zip((a, b), geom.remesh(p, f, edge=.39)))


@needs_igl
@pytest.mark.parametrize("bad", [0, -1, np.nan, np.inf, True, 1.e-20, 900])
def test_target_rejected_before_unbounded_refinement(bad):
    with pytest.raises(ValueError, match="edge"):
        geom.remesh(P, F, edge=bad)


@needs_igl
def test_invalid_shells_refused_before_native_edits():
    for faces in (F[:-1], np.vstack((F, F[0])), F[:, [0, 1, 1]], F[:, ::-1]):
        with pytest.raises(ValueError):
            geom.remesh(P, faces, edge=.1)
    with pytest.raises(ValueError, match="one closed"):
        geom.remesh(np.vstack((P, P + 4)), np.vstack((F, F + 6)), edge=.2)
    for bad in (-.01, 1.5, np.nan, True):
        with pytest.raises(ValueError, match="amount"):
            geom.smooth_mesh(P, F, amount=bad)
    for bad in (-1, 0, 1.5, True):
        with pytest.raises(ValueError, match="iterations"):
            geom.smooth_mesh(P, F, iterations=bad)


def test_missing_solver_says_which_package_and_python(monkeypatch):
    monkeypatch.setitem(sys.modules, "igl", None)
    with pytest.raises(GreenwareError) as caught:
        geom.remesh(P, F, edge=.2)
    assert "libigl" in caught.value.next and sys.executable in caught.value.next


@needs_igl
def test_edges_are_chosen_at_stored_mesh_precision():
    # A final bit from platform maths must not decide which of two short
    # edges is collapsed. The author sees the same input mesh in both cases.
    other = np.nextafter(P, np.copysign(np.inf, P))
    other[P == 0] = 0
    np.testing.assert_array_equal(P.astype("f4"), other.astype("f4"))
    for edge in (.22, .39):
        a, b = geom.remesh(P, F, edge=edge)
        x, y = geom.remesh(other, F, edge=edge)
        np.testing.assert_array_equal(a, x)
        np.testing.assert_array_equal(b, y)


@needs_igl
def test_a_millimetre_target_far_from_the_origin_counts_storage_precision():
    p = 10_000 + np.sign(P) * .0015
    with pytest.raises(ValueError, match="stored mean edge") as fault:
        geom.remesh(p, F, edge=.0015 * np.sqrt(2))
    assert "at=" in fault.value.next


@needs_igl
def test_weathered_boulder_through_all_routes(workspace):
    name = "moraine.gw.py"
    shutil.copy(Path(__file__).parent / "fixtures" / name, workspace)
    built = three_ways("build", program=name)
    assert "bundle" in built, built
    path = workspace / built["bundle"] / "moraine.glb"
    assert three_ways("check", bundle=built["bundle"])["ok"]
    report, = validate_glbs([path])
    assert not report["errors"] and not report["warnings"]
    print("MORAINE", hashlib.sha256(path.read_bytes()).hexdigest())
