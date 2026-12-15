"""Local plane separation, clipped contact and bounded dense-shell comparisons."""
from types import SimpleNamespace
import tracemalloc

import numpy as np
import pytest

from greenware.measure import surface


def _read(first, second):
    parts = [SimpleNamespace(group="a"), SimpleNamespace(group="b")]
    faces = {i: SimpleNamespace(faces=np.asarray(f, float).reshape(-1, 3, 3))
             for i, f in enumerate((first, second))}
    return surface.flush_faces(faces, parts)


@pytest.mark.parametrize("translation", [(0, 0, 0), (0, 0, -1.7), (-19.3, 11.4, 22.7)])
@pytest.mark.parametrize("gap, warns", [(.00255, False), (.0001, True)])
def test_translation_does_not_change_the_gap(translation, gap, warns):
    z = np.array([1.70, 1.70, 1.73])
    x = .2 * z
    tri = np.column_stack((x, [0., .02, 0.], z))
    other = tri.copy()
    other[:, 0] += gap + .0015 * (z - 1.70)
    answer = _read(tri + translation, other + translation)
    assert bool(answer) == warns
    if warns:
        assert answer[0]["area_m2"] == pytest.approx(.000306, abs=1e-6)
        assert answer[0]["parts"] == [0, 1]
    assert not _read(tri + translation, other[::-1] + translation)


@pytest.mark.parametrize("axes", [(0, 1, 2), (2, 0, 1), (1, 2, 0)])
def test_only_the_near_portion_of_a_tilted_surface_counts(axes):
    # 10 by 20 cm rectangle over another with a 0 to 2 mm gap from left to right.
    # Co-oriented (< 0.8 degree), so take the first quarter of this 20 cm wide rectangle.
    quad = np.array([[0., 0., 0.], [.2, 0., 0.], [.2, .1, 0.], [0., .1, 0.]])
    faces = quad[[[0, 1, 2], [2, 3, 0]]]
    other = faces.copy()
    other[:, :, 2] = other[:, :, 0] * .01
    for offset in ([0., 0., 0.], [14.2, -35.7, 3.2]):
        a = faces[:, :, axes] + offset
        b = other[:, :, axes] + offset
        result, = _read(a, b)
        assert result["area_m2"] == pytest.approx(.005, abs=1.e-6)
        reverse, = _read(b, a)
        assert reverse["area_m2"] == pytest.approx(.005, abs=1.e-6)


def test_a_dense_shell_does_not_allocate_the_product_of_the_face_counts():
    # Two offset sloping panels, each with 4,096 distributed triangles.
    u, v = np.indices((64, 64)).reshape(2, -1) * .006
    starts = np.column_stack((u, v, v * .4))
    a = starts[:, None, :] + [[0, 0, 0], [.005, 0, 0], [0, .005, .002]]
    b = a + [0, 0, .0014]
    # Preserve a single close pair near the end of the two arrays.
    b[-1] = a[-1] + [0, 0, .00005]
    active = tracemalloc.is_tracing()
    if not active:
        tracemalloc.start()
    try:
        before, _ = tracemalloc.get_traced_memory()
        tracemalloc.reset_peak()
        row, = _read(a, b)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        if not active:
            tracemalloc.stop()
    assert row["area_m2"] == pytest.approx(.000013, abs=.000001)
    assert peak - before < 64 * 1024 * 1024  # one unpruned float matrix alone would need 128 MiB


def test_offset_advice_uses_a_face_whose_polygon_actually_overlaps():
    # At z=0 the boxes meet but the triangles do not. At x=.5 the
    # second pair actually overlap, so only +X is a useful offset.
    tri = np.array([[0., 0., 0.], [.1, 0., 0.], [0., .1, 0.]])
    a = np.stack((tri, tri[:, [2, 0, 1]] + [.5, 0., 0.]))
    b = a + np.array([[[.06, .06, .0001]], [[.0001, 0., 0.]]])
    row, = _read(a, b)
    assert row["area_m2"] == .005
    assert row["normal"] == [1., 0., 0.]


def test_tilted_disjoint_boxes_cannot_replace_the_reported_axis():
    tri = np.array([[1., 0., 0.], [1.1, 0., 0.], [1., .1, 0.]])
    a = np.stack((tri, tri[:, [2, 0, 1]] + [1.5, -1., 0.]))
    b = a.copy()
    b[0] += [.06, .06, .0001]
    b[0, :, 2] += .002 * (b[0, :, 0] - 1.06)
    b[1, :, 0] += .0001
    row, = _read(a, b)
    assert row["normal"] == [1., 0., 0.]
    assert row["area_m2"] == .005
