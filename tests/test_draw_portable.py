"""Roundoff found by rebuilding a market kit with different math libraries."""
import numpy as np

from greenware.draw.curved import draw_sweep
from greenware.draw.kinds import _cap_uv, draw_box
from greenware.draw.mesh import Mesh, place
from greenware.geom.profiles import profile_circle


def test_diagonal_tile_cancels_before_translation():
    tile = draw_box({"size": [.129, .129, .006]})
    for angle in [45., np.nextafter(45., 0.), np.nextafter(45., 90.)]:
        m = place([1.76, 6e-19, .34], [0., 0., angle])
        turned = tile.transformed(m)
        zero = tile.positions[:, 0] == -tile.positions[:, 1]
        assert zero.sum() > 0 and np.all(turned.positions[zero, 1] == 6e-19)
        assert np.all(np.abs(turned.positions[~zero, 1]) > .09)


def test_small_authored_components_survive_rotation():
    points = np.array([[1.e-20, 0., 1.e-21]])
    pin = Mesh(points, np.array([[1., 0., 1.e-16]]), np.ones((1, 2)), np.empty((0, 3)))
    r = pin.transformed(place(turn=[0., 0., 45.]))
    assert np.all(r.positions > 0) and r.normals[0, 2] == 1.e-16
    assert np.array_equal(pin.positions, points)


def test_generated_cap_extrema_tie_only_within_roundoff():
    p = np.array([[0., 0.], [.25, 4.e-16], [.5, 6.e-14], [1., 1.]])
    uv = _cap_uv(p)
    assert np.array_equal(uv[:, 1], [0., 0., 6.e-14, 1.])
    assert np.array_equal(uv[:, 0], p[:, 0])


def test_hexagonal_rail_caps_and_normals_share_zero():
    rail = draw_sweep({"outline": profile_circle(.014, sides=6).tolist(),
                       "path": [[0., 0., 3.005], [.34, 0., 3.0206944444444446]]})
    assert np.count_nonzero(rail.uv0[-12:, 1] == 0) == 4
    assert np.abs(rail.normals[rail.normals != 0]).min() > 1.e-6
    np.testing.assert_allclose(np.linalg.norm(rail.normals, axis=1), 1.)
