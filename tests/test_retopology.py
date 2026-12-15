"""Retain landmarks, attribute correspondence and directed borders across changes in density."""
from collections import Counter

import numpy as np
import pytest

from greenware.retopology import bridge_loops, project_surface, resample_loop


def ring(count, z):
    t = np.arange(count) * (2 * np.pi / count)
    return np.column_stack((np.cos(t), np.sin(t), np.full_like(t, z)))


def test_resample_holds_anchors_and_transfers_the_same_channels():
    p = np.array([[0, 0, 2.], [1, 0, 2], [3, 0, 2], [3, 1, 2], [0, 1, 2]])
    a = resample_loop(p, 8, pins=[0, 4, 3, 2])
    np.testing.assert_array_equal(a.pins, [0, 3, 4, 7])
    np.testing.assert_array_equal(a.positions[a.pins], p[[0, 2, 3, 4]])
    np.testing.assert_allclose(np.linalg.norm(a.positions - np.roll(a.positions, 1, axis=0), axis=1), 1)
    np.testing.assert_allclose(a.sample(p), a.positions)
    weight = p[:, 0] / 3.
    np.testing.assert_allclose(a.sample(weight) + a.sample(1 - weight), 1)
    np.testing.assert_allclose(np.linalg.norm(a.sample(p, unit=True), axis=1), 1)
    np.testing.assert_allclose(resample_loop(p, 8).positions, a.positions)


@pytest.mark.parametrize("m,n", [(30, 24), (3, 25), (19, 5), (8, 8), (97, 96)])
def test_bridge_keeps_both_rims_without_twists_or_t_junctions(m, n):
    a, b = np.arange(m), np.arange(n) + m
    p = np.vstack((ring(m, 0.), ring(n, 1.)))
    f = bridge_loops(a, b)
    assert f.shape == (m + n, 3)
    assert f.max() < len(p)
    np.testing.assert_array_equal(bridge_loops(a, b, flip=True), f[:, ::-1])
    edges = Counter((u, v) for tri in f for u, v in zip(tri, np.roll(tri, -1)))
    assert all(count == 1 for count in edges.values())
    assert {e for e in edges if e[::-1] not in edges} == (
        set(zip(a, np.roll(a, -1))) | set(zip(np.roll(b, -1), b)))
    u, v, w = p[f].transpose(1, 0, 2)
    assert np.all((np.cross(v - u, w - u)[:, :2] * (u + v + w)[:, :2]).sum(axis=1) > 0.)
    if m == n:
        assert np.all(f[::2, 0] == a) and np.all(f[::2, 2] == b)


def test_pins_fix_arbitrary_panel_correspondence():
    a = resample_loop(ring(16, 0.), 9, pins=[4, 8, 14])
    b = resample_loop(ring(16, 1.), 14, pins=[4, 8, 14])
    pins = np.column_stack([a.pins, b.pins])
    f = bridge_loops(range(9), range(9, 23), pins=pins[1:])
    for i, j in pins:
        assert sum(i in row and 9 + j in row for row in f) == 2


def test_projection_preserves_linear_attributes_and_guards_other_layers():
    pytest.importorskip("igl")
    p = np.array([[0, 0, .3], [1, 0, .3], [1, 1, .3], [0, 1, .3]])
    q = np.array([[.1, .8, .305], [.5, .5, .3], [1.01, 0., .3], [.9, .6, .3]])
    f = [[0, 1, 2], [0, 2, 3]]
    hit = project_surface(p, f, q, max_distance=.011)
    np.testing.assert_allclose(hit.positions, hit.sample(p), atol=1.e-12)
    np.testing.assert_allclose(hit.sample(p[:, 0] + p[:, 1]), [.9, 1., 1., 1.5])
    np.testing.assert_allclose(hit.distance_m, [.005, .0, .01, .0], atol=1.e-12)
    np.testing.assert_allclose(hit.fractions.sum(axis=1), 1.)
    one = project_surface(p, f, q[:1], max_distance=.011)
    assert one.positions.shape == (1, 3)
    with pytest.raises(ValueError, match="target 2"):
        project_surface(p, f, q, max_distance=.006)


def test_bad_inputs_cannot_form_broken_strips():
    p = ring(6, 0.)
    for bad in [0, 3.5, True, -3, np.nan]:
        with pytest.raises(ValueError):
            resample_loop(p, bad)
    for bad in [np.vstack([p, p[0]]), p[:2], p * np.nan]:
        with pytest.raises(ValueError):
            resample_loop(bad, 9)
    for pins in [[1, 2, 3], [1, 1], [-1], [6], [True]]:
        with pytest.raises(ValueError):
            resample_loop(p, 3, pins=pins)
    for a, b in [([0, 1], [2, 3, 4]), ([0, 1, 2], [2, 3, 4]), ([0, 0, 1], [2, 3, 4])]:
        with pytest.raises(ValueError):
            bridge_loops(a, b)
    for pins in [[[0, 1]], [[2, 3]], [[1, 2], [2, 1]], [[1.5, .5]], [1]]:
        with pytest.raises(ValueError):
            bridge_loops(range(3), range(3, 6), pins=pins)
    loop = resample_loop(p, 12)
    with pytest.raises(ValueError):
        loop.sample([1., 1.])
    with pytest.raises(ValueError):
        loop.sample(np.zeros((6, 3)), unit=True)
    for f in [[[0, 1, 6]], [[1, 2, 1]]]:
        with pytest.raises(ValueError):
            project_surface(p, f, p, max_distance=.1)


def test_ill_conditioned_projection_cannot_sample_outside_the_promised_radius():
    pytest.importorskip("igl")
    p = np.array([[0., 0., 0.], [1., 0., 0.], [1.25, 1.e-7, 0.]])
    q = np.array([[.692, 3.e-8, .001]])
    try:
        result = project_surface(p, [[0, 1, 2]], q, max_distance=.004)
    except ValueError as error:
        assert "unstable" in str(error) or "max_distance" in str(error)
    else:
        np.testing.assert_allclose(result.positions, result.sample(p), atol=1.e-12)
        assert np.linalg.norm(q - result.sample(p)) <= .004
