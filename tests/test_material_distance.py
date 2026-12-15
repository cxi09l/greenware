"""Detail smaller than a pixel has to survive in the same colours as in the exported asset."""
from PIL import Image
import pytest

from greenware.view.textures import smaller


@pytest.mark.parametrize("srgb, grey", [(True, 188), (False, 128)])
def test_distant_white_strokes_on_black_keep_half_the_light_even_under_transparent_ink(srgb, grey):
    sign = Image.new("RGBA", (8, 2))
    sign.putdata([(255, 255, 255, 0), (0, 0, 0, 255)] * 8)
    for size in [(4, 1), (2, 1), (1, 1)]:
        sign = smaller(sign, srgb)
        assert sign.size == size
        assert sign.getpixel((0, 0)) == (grey, grey, grey, 128)


def test_narrow_non_power_of_two_map_shrinks_in_the_long_direction_only():
    image = Image.new("RGBA", (1, 7), (7, 39, 212, 220))
    for h in (3, 1):
        image = smaller(image, True)
        assert image.size == (1, h)
        assert image.getpixel((0, 0)) == (7, 39, 212, 220)


def test_copies_share_one_texture_per_format_only_for_the_current_draw(monkeypatch):
    from io import BytesIO
    from types import SimpleNamespace

    from greenware.view import device

    png = BytesIO()
    Image.new("RGBA", (10, 3), "plum").save(png, "PNG")
    raw = png.getvalue()
    gpu = object.__new__(device.Renderer)
    calls = []

    def upload(image, fmt, mips):
        calls.append((image.size, fmt, mips))
        return SimpleNamespace(create_view=object)

    monkeypatch.setattr(device, "renderer", lambda _: gpu)
    monkeypatch.setattr(gpu, "texture", upload)
    for _ in range(2):
        with pytest.raises(ValueError, match="abandoned"):
            with device.drawing("gpu"):
                base = gpu.image_view(raw, "rgba8unorm-srgb")
                assert gpu.image_view(bytes(bytearray(raw)), "rgba8unorm-srgb") is base
                assert gpu.image_view(raw, "rgba8unorm") is not base
                raise ValueError("abandoned")
        assert gpu._images is None
    assert calls == [((10, 3), "rgba8unorm-srgb", 4), ((10, 3), "rgba8unorm", 4)] * 2
