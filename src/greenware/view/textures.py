"""Texture filtering for the glTF sampler used by both assets and scenes."""

import numpy as np
from PIL import Image

_DECODE = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in np.arange(256) / 255]


def smaller(image: Image.Image, srgb: bool) -> Image.Image:
    """Average texels in linear light. Alpha and data maps already use linear, independent channels."""
    size = max(1, image.width // 2), max(1, image.height // 2)

    def channel(name):
        band = image.getchannel(name)
        if not srgb or name == "A":
            return band.resize(size, Image.Resampling.BOX)
        values = np.asarray(band.point(_DECODE, "F").resize(size, Image.Resampling.BOX))
        encoded = np.where(values <= .0031308, values * 12.92, 1.055 * values ** (1 / 2.4) - .055)
        return Image.fromarray(np.rint(encoded * 255).astype(np.uint8))

    return Image.merge("RGBA", tuple(channel(c) for c in "RGBA"))
