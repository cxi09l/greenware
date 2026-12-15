"""Contact decisions must agree with measured surface gaps, including open leaves."""
import numpy as np
import pytest

from greenware.measure.contacts import TOLERANCE, connected
from greenware.measure.surface import Surface, surface_gap


def surface(*faces):
    return Surface(np.array(faces, dtype=np.float64), np.zeros((len(faces), 3, 2)))


def compare(a, b):
    expected = [[2, 8]] if surface_gap(a, b) <= TOLERANCE else [[2], [8]]
    assert connected({2: a, 8: b}) == expected
    assert connected({2: b, 8: a}) == expected


FLOOR = [[-2, -2, 0], [2, -2, 0], [0, 2, 0]]


def test_a_gap_rounding_to_the_limit_survives_both_orders_of_the_face_filter():
    high = surface(np.array(FLOOR) + [0, 0, TOLERANCE])
    low = surface(np.array(FLOOR) - [0, 0, 1e-25])
    assert surface_gap(high, low) == TOLERANCE
    assert connected({2: high, 8: low}) == [[2, 8]]
    assert connected({2: low, 8: high}) == [[2, 8]]


@pytest.mark.parametrize("z", [0., .999 * TOLERANCE, TOLERANCE, 1.001 * TOLERANCE, .25])
def test_edge_near_an_edge_with_neither_endpoint_over_a_face(z):
    compare(surface(FLOOR), surface([[-3, 0, z], [3, 0, z], [0, 0, 3]]))


def test_open_triangles_include_a_piercing_segment_and_disjoint_boxes_within_bounds():
    floor = surface(FLOOR)
    compare(floor, surface([[-3, 0, -1], [3, 0, -1], [0, 0, 1]]))
    compare(floor, surface([[1.7, 1.7, -1], [1.7, 1.9, 1], [1.9, 1.8, 0]]))
    compare(floor, surface([[0, 0, 0], [.4, 0, 0], [-.4, 0, 0]]))


def test_scattered_open_surfaces_match_the_exact_gap():
    rng = np.random.default_rng(2041)
    for count in (1, 2, 5):
        for i in range(8):
            a, b = rng.normal(size=(2, count, 3, 3))
            b[:, :, 2] += (i % 4) / 2.
            compare(surface(*a), surface(*b))


def test_contact_in_the_last_pair_after_many_overlapping_bounds():
    # The early triangles overlap the floor's bounds but stay outside its sloping edge.
    a = np.repeat(np.array([FLOOR], float), 70, axis=0)
    a[:-1, :, 2] = .85
    far = [[1.8, 1.8, -1], [1.85, 1.8, 1], [1.85, 1.9, 0]]
    b = np.repeat(np.array([far], float), 270, axis=0)
    b[-1] = [[-.1, -.1, -.3], [.1, -.1, -.3], [0, 0, .3]]
    assert connected({1: surface(*a), 2: surface(*b)}) == [[1, 2]]
