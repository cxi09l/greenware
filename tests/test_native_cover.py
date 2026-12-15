"""Guard the search grid separately from the exact polygon report."""
from __future__ import annotations

import numpy as np
import pytest

from greenware import _native
from greenware.measure import raster


def cases():
    # Every side, a flat edge through sample centres, a shared diagonal, a puncture
    # too thin to see and a zero-area line. Include reversed winding and duplicates.
    t = np.array([[[.5, .5], [4.5, .5], [4.5, 4.5]],
                  [[.5, .5], [4.5, 4.5], [.5, 4.5]],
                  [[.02, 0.], [.04, 6.], [.02, 5.]],
                  [[-.5, 0.], [1., 3.], [2., 5.]]])
    yield t, 0., 6, 1., 0., 7, 1.
    yield np.stack((t[0], t[0, ::-1], t[0])), 1., 4, 1., 1., 6, 1.
    yield t[2:], 0., 20, .01, 0., 100, .05
    yield np.empty((0, 3, 2)), 0., 1, .04, 0., 20, .1
    rng = np.random.default_rng(8421)
    for n, unit in [(64, 1.), (127, .005), (2053, .003)]:
        # Snap to half-cells, then take each of the two closest binary values.
        p = rng.integers(-35, 75, (n, 3, 2)) * unit / 2
        for tri in [p, np.nextafter(p, np.inf), np.nextafter(p, -np.inf), p + rng.normal(size=p.shape) * unit]:
            yield tri, -10 * unit, 36, unit, -4 * unit, 34, unit


def test_the_reference_and_compiled_search_keep_each_boundary_sample(monkeypatch):
    monkeypatch.delenv("GREENWARE_NATIVE", raising=False)
    module = _native._load_extension()
    pair = _native.REGISTRY["grid_counts"]
    for args in cases():
        expected = pair.python(*args)
        assert pair.supports(*args)
        if module is not None:
            # Compare the actual result, even if a mistaken fallback would match too.
            got = pair.compiled(module.grid_counts, *args)
            assert got is not None
            np.testing.assert_array_equal(got, expected)
        np.testing.assert_array_equal(raster._row_counts(*args), expected)
        assert expected.dtype == np.int64 and expected.flags.writeable
    np.testing.assert_array_equal(raster._row_counts(*next(cases())), [5, 5, 5, 5, 5, 0, 0])


def test_the_wrapper_preserves_unusual_numpy_inputs(monkeypatch):
    args = next(cases())
    tri, grid = args[0], args[1:]
    pair = _native.REGISTRY["grid_counts"]
    monkeypatch.setattr(_native, "_load_extension", lambda: pytest.fail("unsupported input entered the kernel"))
    for other in (tri[:, ::-1], tri.astype("f4"), tri.astype(">f8")):
        assert not pair.supports(other, *grid)
        np.testing.assert_array_equal(raster._row_counts(other, *grid), pair.python(other, *grid))
    for nx, ny in [(0, 1), (1, 0), (2**36, 10), (2, 2**31)]:
        assert not pair.supports(tri, 0., nx, 1., 0., ny, 1.)


def test_the_kernel_validates_the_buffers_before_it_scans():
    module = _native._load_extension()
    if module is None:
        pytest.skip("plain Python install")
    tri, *grid = next(cases())
    counts = np.full(7, -1, dtype=np.int64)
    for source, dest in [(tri[0], counts), (tri[:, ::-1], counts), (tri, counts[1:]), (tri, counts[::-1])]:
        with pytest.raises(ValueError):
            module.grid_counts(source, *grid, dest)
    for bad in [0., np.nan, np.inf, -1.]:
        with pytest.raises(ValueError):
            module.grid_counts(tri, 0., 7, bad, 0., 7, 1., counts)
    tri[0, 0, 0] = np.nan
    assert not module.grid_counts(tri, *grid, counts)
    np.testing.assert_array_equal(counts, -1)
    counts.setflags(write=False)
    with pytest.raises(ValueError):
        module.grid_counts(tri, *grid, counts)


def test_a_rejected_oversize_scan_delegates_to_the_original_implementation(monkeypatch):
    args = next(cases())
    tri = args[0].copy()
    tri[0, 0, 1] = 1.e12
    module = _native._load_extension()
    if module is not None:
        assert _native.REGISTRY["grid_counts"].compiled(module.grid_counts, tri, *args[1:]) is None

    class OutOfRange:
        @staticmethod
        def grid_counts(*values):
            values[-1].fill(-99)
            return False

    monkeypatch.setattr(_native, "_load_extension", lambda: OutOfRange())
    monkeypatch.delenv("GREENWARE_NATIVE", raising=False)
    np.testing.assert_array_equal(raster._row_counts(*args), _native.REGISTRY["grid_counts"].python(*args))
