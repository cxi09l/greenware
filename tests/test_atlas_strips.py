"""Repeat-safe atlas strips with positive texel orientation and explicit seam copies."""
from __future__ import annotations

from dataclasses import replace
import builtins

import numpy as np
import pytest

from greenware.errors import GreenwareError
from greenware.geom import StripPatch, pack_strips


def panel(source="canvas", n=19):
    x = np.linspace(-1.125, 2.375, n)
    uv = np.array([(u, v) for u in x for v in (-.375, 1.125)])
    f = np.array([[i, i+2, i+3] for i in range(0, 2*n-2, 2)]
                 + [[i, i+3, i+1] for i in range(0, 2*n-2, 2)])
    xyz = np.column_stack((uv, np.maximum(0., uv[:, 0])**2))
    return StripPatch(source, uv, f, xyz)


def lookup(image, uv):
    h, w = image.shape[:2]
    coords = uv * (w, h) - .5
    u, v = np.floor(coords).astype(int).T
    du, dv = np.moveaxis(coords - np.floor(coords), -1, 0)
    return sum(image[(v+y) % h, (u+x) % w] * wx * wy
               for x, wx in enumerate((1-du, du)) for y, wy in enumerate((1-dv, dv)))


def reduced(image):
    return image.reshape(image.shape[0]//2, 2, image.shape[1]//2, 2).mean(axis=(1, 3))


@pytest.mark.parametrize("axis", ["u", "v"])
@pytest.mark.parametrize("seam", ["compact", "tangent"])
def test_affine_triangle_transfer_across_repeats_and_mips(axis, seam):
    q = panel()
    if axis == "v":
        q = replace(q, uv0=q.uv0[:, ::-1])
    other = replace(q, source="cord", uv0=q.uv0 * [-1, 1])
    inputs = {"base": q, "return": other, "second": replace(q, uv0=q.uv0 + 17.)}
    periods = {"canvas": (64, 64), "cord": (32, 32)}
    images = {name: np.random.default_rng(n).integers(0, 256, shape[::-1], dtype=np.uint8)
              for n, (name, shape) in enumerate(periods.items())}
    originals = (q.uv0.copy(), q.indices.copy())
    layout = pack_strips(inputs, periods, axis=axis, padding=8, alignment=8, seam=seam)
    assert layout.safe_mip >= 3
    atlas = layout.paint(images)
    assert atlas.shape == layout.size[::-1]
    for name, src in inputs.items():
        out = layout.patches[name]
        assert len(out.uv0) > len(src.uv0)
        np.testing.assert_array_equal(out.source_vertices[out.indices], src.indices)
        for channel in (src.positions, np.arange(len(src.uv0)), np.eye(len(src.uv0), 4)):
            np.testing.assert_array_equal(channel[out.source_vertices][out.indices], channel[src.indices])
        # Subpixel interpolation at all corners, all edge midpoints and one interior location.
        bary = np.r_[np.eye(3), (1-np.eye(3))*.5, [[.17, .31, .52]]]
        before = (bary @ src.uv0.astype("f4")[src.indices]).reshape(-1, 2)
        after = (bary @ out.uv0[out.indices]).reshape(-1, 2)
        tile, sheet = images[src.source], atlas
        for _ in range(4):
            np.testing.assert_allclose(lookup(sheet, after), lookup(tile, before), atol=.001)
            tile, sheet = reduced(tile), reduced(sheet)
    np.testing.assert_array_equal(q.uv0, originals[0])
    np.testing.assert_array_equal(q.indices, originals[1])


def test_multiple_registered_maps_keep_order_and_native_orientation():
    q = panel()
    plan = pack_strips({"plate": q}, {"canvas": (16, 24)}, padding=4, alignment=4)
    rgb = np.random.default_rng(52).integers(0, 256, (24, 16, 3), dtype=np.uint8)
    other = 255 - rgb
    albedo = plan.paint({"canvas": rgb})
    normal = plan.paint({"canvas": other})
    assert np.array_equal(255 - albedo, normal)
    region = plan.regions["canvas"]
    start = region.start
    # The gutter continues from the actual source phase, including negative coordinates.
    for d in range(-4, 5):
        np.testing.assert_array_equal(normal[:, start+d], other[:, (region.phase+d) % 16])
    bigger = pack_strips({"plate": q}, {"canvas": (16, 24)}, padding=4, alignment=4,
                         extra={"canvas": 16})
    assert bigger.size[0] == plan.size[0]+16


def test_whole_triangle_wider_than_one_repeat():
    q = replace(panel(), uv0=np.array([[-1.125, 0], [2.375, 0], [.125, .5]]),
                indices=[[0, 1, 2]], positions=None)
    result = pack_strips({"x": q}, {"canvas": (64, 32)}, padding=4, alignment=4)
    out = result.patches["x"]
    assert result.size == (232, 32)
    np.testing.assert_allclose(np.ptp(out.uv0[:, 0])*232, 224., atol=.0001)


def test_reject_bad_dimensions_channels_and_options():
    q, dims = {"p": panel()}, {"canvas": (64, 32)}
    for params in [dict(axis="z"), dict(alignment=3), dict(alignment=False), dict(padding=0),
                   dict(padding=2.0), dict(max_size=8192), dict(seam="merge"),
                   dict(extra={"unused": 1}), dict(extra={"canvas": -1})]:
        with pytest.raises(ValueError):
            pack_strips(q, dims, **params)
    for shape in ((32, False), (1.5, 2), (0, 64), (10, 20, 3)):
        with pytest.raises(ValueError):
            pack_strips(q, {"canvas": shape})
    with pytest.raises(ValueError, match="size|fit"):
        pack_strips(q, dims, max_size=64)
    with pytest.raises(ValueError, match="period"):
        pack_strips({**q, "t": panel("other")}, {**dims, "other": (64, 131)})
    plan = pack_strips(q, dims)
    for bad in ({}, {"canvas": np.zeros((32, 64))}, {"canvas": np.ones((64, 32, 3), np.uint8)},
                {"canvas": np.zeros((32, 64, 5), np.uint8)}):
        with pytest.raises(ValueError):
            plan.paint(bad)


@pytest.mark.parametrize("change", [
    {"indices": [[1, 2, 1000]]}, {"indices": [[-1, 0, 1]]}, {"indices": [[1., 2., 3.]]},
    {"indices": [[True, 2, 3]]}, {"indices": np.empty((0, 3), int)},
    {"uv0": [[0., np.inf]]}, {"uv0": np.full((38, 2), np.nan)},
    {"source": "absent"}, {"positions": np.ones((4, 3))}, {"normals": np.zeros((38, 3))},
])
def test_invalid_patches_fail_early(change):
    with pytest.raises(ValueError):
        pack_strips({"p": replace(panel(), **change)}, {"canvas": (64, 64)})


def test_scipy_is_optional_and_never_a_silent_fallback(monkeypatch):
    original = builtins.__import__

    def guard(name, *args, **kwargs):
        if name == "scipy" or name.startswith("scipy."):
            raise ImportError(name)
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guard)
    q, dims = {"p": panel()}, {"canvas": (64, 64)}
    assert pack_strips(q, dims).patches["p"].indices.shape == (36, 3)
    with pytest.raises(GreenwareError) as exc:
        pack_strips(q, dims, seam="tangent")
    assert exc.value.code == "MISSING_PACKAGE"


def test_solid_swatch_keeps_its_own_mip_cell():
    f = np.array([[0, 1, 2]])
    items = {k: StripPatch(k, np.zeros((3, 2)), f) for k in ("black", "white")}
    periods = {k: (1, 1) for k in items}
    layout = pack_strips(items, periods, padding=32, alignment=64)
    assert layout.size == (128, 1)
    assert layout.safe_mip == 6
    image = layout.paint({"black": np.zeros((1, 1), np.uint8), "white": np.full((1, 1), 255, np.uint8)})
    for _ in range(7):
        for name, value in (("black", 0), ("white", 255)):
            assert np.all(lookup(image, layout.patches[name].uv0) == value)
        image = (image[:, ::2].astype(float)+image[:, 1::2])*.5


def test_subpixel_orientation_loss_is_rejected():
    q = StripPatch("thin", [[0., 0.], [1., 0.], [1., 1e-9]], [[0, 1, 2]])
    with pytest.raises(ValueError, match="precision"):
        pack_strips({"x": q}, {"thin": (64, 64)}, axis="v")


def test_transverse_dimension_uses_common_repeat_without_resampling():
    patches = {"a": panel("one"), "b": panel("two")}
    out = pack_strips(patches, {"one": (64, 24), "two": (64, 32)}, padding=8, alignment=8)
    assert out.size[1] == 96
    r = out.regions["one"]
    y = np.broadcast_to(np.arange(24, dtype=np.uint8)[:, None], (24, 64))
    image = out.paint({"one": y, "two": np.zeros((32, 64), np.uint8)})
    np.testing.assert_array_equal(image[:, r.start], np.arange(96) % 24)


def test_a_cut_can_avoid_a_fold_at_no_extra_pixel_cost():
    src = panel()
    # The compact plan has a seam at vertex 6. Put a right angle there.
    p = src.positions.copy()
    p[:, 2] = np.maximum(0., p[:, 0]-p[6, 0])
    p[:, 0] = np.minimum(p[:, 0], p[6, 0])
    q = {"p": replace(src, positions=p)}
    dims = {"canvas": (64, 64)}
    simple = pack_strips(q, dims, padding=8, alignment=8)
    smooth = pack_strips(q, dims, padding=8, alignment=8, seam="tangent")
    assert simple.size == smooth.size
    assert np.count_nonzero(simple.patches["p"].source_vertices == 6) == 2
    assert np.count_nonzero(smooth.patches["p"].source_vertices == 6) == 1
    with pytest.raises(ValueError, match="positions"):
        pack_strips({"p": replace(src, positions=None)}, dims, seam="tangent")


def test_mirrored_and_degenerate_uv_triangles_keep_their_signed_area_class():
    uv = np.array([[-.5, 0], [0., 1.], [.5, 0], [.5, .5], [.5, 1.]])
    f = np.array([[0, 1, 2], [0, 2, 1], [2, 3, 4]])
    q = StripPatch("paper", uv, f)
    plan = pack_strips({"fold": q}, {"paper": (64, 64)})
    out = plan.patches["fold"]
    a, b, c = out.uv0[out.indices].transpose(1, 0, 2)
    u, v = b-a, c-a
    assert np.sign(u[:, 0]*v[:, 1] - u[:, 1]*v[:, 0]).tolist() == [-1, 1, 0]
