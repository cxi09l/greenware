"""Pack upright images with their own repeating borders. The same names and sizes give the same UVs."""
from __future__ import annotations

from io import BytesIO

import numpy as np

from greenware.record.limits import LIMITS


def layout(sizes: dict[str, tuple[int, int]], gutter: int) -> dict:
    """Try every power-of-two shelf width, choosing the smallest image, then the shortest long side."""
    edge = LIMITS["texture_dim"]
    if isinstance(gutter, bool) or not isinstance(gutter, int) or gutter < 1:
        raise ValueError("atlas gutter must be a positive whole number of texels")
    if not sizes:
        raise ValueError("atlas needs at least one named image")
    order = sorted(sizes, key=lambda k: (-sizes[k][1], -sizes[k][0], k))
    best = None
    for power in range(edge.bit_length()):
        width = 1 << power
        x = y = row_height = 0
        regions = {}
        for key in order:
            w, h = sizes[key]
            dx, dy = w + 2 * gutter, h + 2 * gutter
            if dx > width:
                break
            if x + dx > width:
                x, y, row_height = 0, y + row_height, 0
            if y + dy > edge:
                break
            regions[key] = [x + gutter, y + gutter, w, h]
            x += dx
            row_height = max(row_height, dy)
        else:
            height = 1 << (y + row_height - 1).bit_length()
            score = (width * height, max(width, height), height)
            if best is None or score < best[0]:
                best = score, dict(size=[width, height], gutter=gutter, regions=regions)
    if best is None:
        raise ValueError(f"atlas with {gutter} texels of gutter per edge does not fit in {edge} x {edge}. "
                         "Use smaller images or split the materials between atlases")
    return best[1]


def pack(images, *, gutter, replace, mr_maps):
    return pack_maps(images, gutter=gutter, replace=replace, mr_maps=mr_maps)[:3]


def pack_maps(images, *, gutter, replace, mr_maps, normal_maps=None, occlusion_maps=None):
    from PIL import Image

    from greenware.author.asset import _encode_texture, _name

    if not isinstance(images, dict) or not images:
        raise ValueError("atlas images must map region names to images")
    if replace is not None and not isinstance(replace, dict):
        raise ValueError("atlas replace must map existing regions to images of the same size")
    for key in replace or {}:
        if key not in images:
            raise ValueError(f"cannot replace missing atlas region {key!r}. Use one of {list(images)}")
    if mr_maps is not None and (not isinstance(mr_maps, dict) or mr_maps.keys() != images.keys()):
        raise ValueError("atlas mr_maps must give a metallic-roughness image for each base image")

    for maps, field in ((normal_maps, "normal_maps"), (occlusion_maps, "occlusion_maps")):
        if maps is not None and (not isinstance(maps, dict) or maps.keys() != images.keys()):
            raise ValueError(f"atlas {field} must give an image for each base image")

    def read(key, source, *, size=None, normal=False):
        raw = _encode_texture(source, f"atlas region {key!r}")
        if normal:
            from greenware.author.asset import _require_rgb_normal

            _require_rgb_normal(source, raw, f"atlas {key!r} normal_map")
        with Image.open(BytesIO(raw)) as im:
            if size is not None and im.size != size:
                raise ValueError(f"atlas region {key!r} requires an image of the same size, "
                                 f"{size[0]} x {size[1]}, got {im.width} x {im.height}")
            return im.convert("RGBA")

    # Count the space before retaining images. Even a collection of tiny compressed PNGs can be too large.
    sizes = {}
    for key, source in images.items():
        _name("atlas region", key)
        with Image.open(BytesIO(_encode_texture(source, f"atlas region {key!r}"))) as im:
            sizes[key] = im.size
    plan = layout(sizes, gutter)

    def paint(sources, *, normal=False, occlusion=False):
        if sources is None:
            return None
        # Empty texels reach the coarsest mips. A black normal points into
        # the surface and red zero would make empty space fully occluded.
        fill = (128, 128, 255, 255) if normal else (255, 255, 0, 255) if occlusion else (0, 0, 0, 0)
        canvas = Image.new("RGBA", plan["size"], fill)
        for key, (x, y, w, h) in plan["regions"].items():
            tile = np.asarray(read(key, sources[key], size=(w, h), normal=normal))
            edge = np.pad(tile, ((gutter, gutter), (gutter, gutter), (0, 0)), mode="wrap")
            canvas.paste(Image.fromarray(edge), (x - gutter, y - gutter))
        return canvas

    mr = paint(mr_maps, occlusion=occlusion_maps is not None)
    ao = mr if occlusion_maps is mr_maps else paint(occlusion_maps, occlusion=True)
    return plan, paint({**images, **(replace or {})}), mr, paint(normal_maps, normal=True), ao
