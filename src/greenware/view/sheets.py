"""Compose the canonical review and the optional close, distance, part and value selections."""

from __future__ import annotations

from contextvars import ContextVar
from io import BytesIO
import os

import numpy as np
from PIL import Image, ImageDraw, PngImagePlugin

from greenware.errors import GreenwareError
from greenware.matrix.compare import switch_distances
from greenware.view.scene import CLAY_BACKGROUND, bounds, clay_view, figure_mesh, floor_mesh, level_mesh, wind_roots

SIZE = 256

SIDES = {
    "front": (0, 0, 1),
    "right": (1, 0, 0),
    "back": (0, 0, -1),
    "left": (-1, 0, 0),
    "top": (0, 1, 0),
    "bottom": (0, -1, 0),
}
OBLIQUE = (0.62, 0.32, 1.0)
PICTURES = ("sheet.png", "values.png", "wind.png")
# A public review includes close-ups unless only the values picture is needed.
# Leave the low-level renderer's original layout available for byte comparisons.
CLOSE_UPS: ContextVar[bool | None] = ContextVar("close_ups", default=None)


def selected(names, choices, field):
    if names is None:
        return list(choices)
    if not names or len(names) > 64 or any(name not in choices for name in names):
        step = f"choose from {', '.join(map(str, choices))}"
        if field == "sides":
            # A corner, or any other camera, is picture's: say so, with a call that works.
            step += (". For a corner such as front_right, or a camera of your own, use picture: picture(bundle, "
                     "views=[{'at': '<group>', 'from': 'front_right', 'fit': True}]); on the command line, greenware "
                     "picture --bundle out/<asset> --views '[{\"at\": \"<group>\", \"from\": \"front_right\", "
                     "\"fit\": true}]'")
        raise GreenwareError("BAD_ARGUMENT", f"invalid {field} selection", step)
    return list(dict.fromkeys(names))


def sheet_layout(count, cols, close_ups=0):
    """Return the sheet size and each rendered rectangle, excluding titles and legends. The last `close_ups` cells,
    each far level drawn close up, start a row of their own below the others, which keep their places."""
    cols = min(cols, count)
    rest = count - close_ups
    above = (rest + cols - 1) // cols
    rows = above + (close_ups + cols - 1) // cols
    gap, header, label = 6, 34, 26
    dx, dy = SIZE + gap, SIZE + label + gap
    rectangles = []
    for i in range(count):
        row, col = divmod(i, cols) if i < rest else divmod(i - rest, cols)
        x, y = gap + col * dx, header + (row if i < rest else above + row) * dy
        rectangles.append((x, y, x + SIZE, y + SIZE))
    return (cols * dx + gap, header + rows * dy), rectangles


def compose(asset, name, tiles, cols, close_ups=0, *, clay=False):
    dimensions, rectangles = sheet_layout(len(tiles), cols, close_ups)
    image = Image.new("RGB", dimensions, (27, 31, 34))
    draw = ImageDraw.Draw(image)
    look = "look-1   /   clay" if clay else "look-1"
    draw.text((rectangles[0][0] + 3, 10), f"{asset}   /   {name[:-4]}   /   {look}", fill=(231, 237, 239))
    for (title, picture), (x, y, _, _) in zip(tiles, rectangles):
        image.paste(picture, (x, y))
        draw.text((x + 3, y + SIZE + 5), title, fill=(230, 234, 236))
        if name == "values.png":
            # Match the shader's linear stops and the colour target's sRGB transfer.
            stops = np.array([[0.035, 0.055, 0.52], [0.02, 0.72, 0.54], [1.0, 0.65, 0.025]])
            t = np.linspace(0.0, 1.0, 50)
            colour = np.column_stack([np.interp(t, [0.0, 0.5, 1.0], c) for c in stops.T])
            srgb = np.where(colour <= 0.0031308, 12.92 * colour, 1.055 * colour ** (1 / 2.4) - 0.055)
            ramp = Image.fromarray(np.uint8(np.round(255 * srgb))[None, :, :])
            image.paste(ramp.resize((50, 5)), (x + SIZE - 54, y + SIZE + 11))
    data = BytesIO()
    info = PngImagePlugin.PngInfo()
    info.add_text("Greenware", f"look-1/{asset}/{name}" + ("/clay" if clay else ""))
    image.save(data, "PNG", pnginfo=info, compress_level=3)
    return data.getvalue()


def _validate_draw_args(bundle, *, sides, distances, parts, values, device):
    side = bundle.sidecar
    if device not in ("auto", "gpu", "cpu"):
        raise GreenwareError("BAD_ARGUMENT", f"unknown device {device!r}", "choose auto, gpu or cpu")
    sides = selected(sides, SIDES, "sides")
    channels = side["values"]
    ordered = sorted(channels, key=lambda n: (channels[n]["set"], channels[n]["channel"]))
    values = selected(values, ordered, "values")
    part_ids = None
    if parts is not None:
        known = {key for p in side["parts"] for key in (p["group"], str(p["id"]))}
        wanted = selected([str(p) for p in parts], sorted(known), "parts")
        part_ids = [p["id"] for p in side["parts"] if p["group"] in wanted or str(p["id"]) in wanted]
    switches = switch_distances(side)
    if distances is None:
        distances = switches
    elif (
        not isinstance(distances, list)
        or len(distances) > 64
        or any(not isinstance(d, (float, int)) or not np.isfinite(d) or d <= 0 for d in distances)
    ):
        raise GreenwareError("BAD_ARGUMENT", "invalid viewing distance", "give positive distances in metres")
    return sides, distances, part_ids, values, switches


def review(bundle, **options):
    """The layout used by build, sheet and picture, including every far level up close."""
    token = CLOSE_UPS.set(CLOSE_UPS.get() is not False)
    try:
        return draw(bundle, **options)
    finally:
        CLOSE_UPS.reset(token)


def draw(bundle, *, sides=None, distances=None, parts=None, values=None, device="auto", wind_only=False, clay=False):
    """Render review sheets via the isolated WebGPU worker (or in-process when GREENWARE_VIEW_IN_PROCESS=1)."""
    close_ups = bool(CLOSE_UPS.get())
    _validate_draw_args(bundle, sides=sides, distances=distances, parts=parts, values=values, device=device)
    if clay:
        bundle = clay_view(bundle)
    if os.environ.get("GREENWARE_VIEW_IN_PROCESS") == "1":
        return _draw_in_process(
            bundle, sides=sides, distances=distances, parts=parts, values=values, device=device, wind_only=wind_only,
            close_ups=close_ups, clay=clay,
        )
    from greenware.view.worker import draw_in_worker

    return draw_in_worker(
        bundle, sides=sides, distances=distances, parts=parts, values=values, device=device, wind_only=wind_only,
        close_ups=close_ups, clay=clay,
    )


def _draw_in_process(bundle, *, sides=None, distances=None, parts=None, values=None, device="auto", wind_only=False,
                     cell=None, close_ups=True, clay=False):
    from greenware.view.device import drawing

    side = bundle.sidecar
    channels = side["values"]
    at_switches = distances is None and close_ups  # the sheet's own distances: each far level close up as well
    sides, distances, part_ids, values, switches = _validate_draw_args(
        bundle, sides=sides, distances=distances, parts=parts, values=values, device=device,
    )
    with drawing(device) as gpu:
        roots = wind_roots(bundle)
        count = 1 if wind_only else len(side["levels"])
        meshes = [level_mesh(bundle, k, part_ids, roots) for k in range(count)]
        lo, hi = bounds(meshes[0])
        centre = (hi + lo) * 0.5
        radius = max(float(np.linalg.norm(hi - lo) * 0.57), 0.0001)
        al, ah = bundle.bounds()
        ground = float(al[2])
        height = max(float(ah[2] - ground), 1e-6)
        for behaviour in side.get("behaviours", []):
            if behaviour["name"] == "wind":
                height = behaviour.get("reference_height", height)
        batches = [[gpu.upload(mesh) for mesh in level] for level in meshes]
        ground_batch = gpu.upload(floor_mesh(centre, radius, ground - radius * 0.0002, clay=clay))
        tiles = []

        def take(group, description, metadata, scene, direction, *, target=centre, span=radius, **params):
            if cell is not None:
                cell(len(tiles) + 1)
            if clay:
                params["clear"] = CLAY_BACKGROUND
            picture = gpu.tile(scene, target, span, direction, **params)
            tiles.append(metadata)
            group.append((description, picture))

        beauty, false_colour, wind = [], [], []

        def wind_strip():
            for step in range(4):
                phase = step / 4
                take(
                    wind,
                    f"{phase:.2f} turns",
                    {"kind": "wind", "turns": phase},
                    [*batches[0], ground_batch],
                    OBLIQUE,
                    wind=(ground, height, 2 * np.pi * phase, 1.0),
                )

        if wind_only:
            wind_strip()
            return gpu.info, tiles, {"wind.png": compose(bundle.asset, "wind.png", wind, 4, clay=clay)}

        for name in sides:
            # Fit each planar inspection view to its visible axes. Depth still spans the full model.
            width = 1.14 * max(float(np.max((hi - lo)[np.array(SIDES[name]) == 0])), 1e-8)
            take(
                beauty,
                f"{name.title()}   /   {width:.4g} m across",
                {"kind": "side", "side": name, "level": 0, "width_m": width},
                batches[0] if name == "bottom" else [*batches[0], ground_batch],
                SIDES[name],
                width_m=width,
            )
        for d in distances:
            level = sum(d >= s for s in switches)
            far_floor = gpu.upload(floor_mesh(centre, max(radius, d), ground - radius * 0.0002, clay=clay))
            # A level calibrated to a cover target shows its worst band's change beside its own target (M1-13).
            cover = side["levels"][level].get("cover") if level else None
            said = ("" if cover is None else f"   /   cover {cover['change']:.1%}" +
                    (f" of {cover['limit']:.0%}" if cover["limit"] is not None else ", not judged"))
            take(
                beauty,
                f"{d:.4g} m   /   level {level}{said}",
                {"kind": "distance", "level": level, "metres": d, **({"cover": cover} if cover else {})},
                [*batches[level], far_floor],
                OBLIQUE,
                distance=d,
            )
        figure = figure_mesh(float(hi[0] + 0.41), ground, float(centre[2]))
        fig_lo, fig_hi = bounds([figure])
        low, high = np.minimum(lo, fig_lo), np.maximum(hi, fig_hi)
        mid, extent = (high + low) * 0.5, max(float(np.linalg.norm(high - low) * 0.56), 0.001)
        take(
            beauty,
            "1.75 m figure",
            {"kind": "scale", "figure_m": 1.75},
            [*batches[0], gpu.upload(figure), gpu.upload(floor_mesh(mid, extent, ground - extent * 0.0002, clay=clay))],
            (0.09, 0.09, 1.0),
            target=mid,
            span=extent,
        )
        # Each far level close up, framed as the first side is, so its shape can be judged beside full detail. Below
        # the other cells, in a row of their own (a proposal, 12 December 2026).
        close_ups = len(batches) - 1 if at_switches else 0
        near = sides[0]
        across = 1.14 * max(float(np.max((hi - lo)[np.array(SIDES[near]) == 0])), 1e-8)
        skin_rows = close_ups and bundle.skin is not None
        if skin_rows:
            # One column per level. Use a common frame that includes the bent limbs.
            sample = side["skeleton"]["clip"]["samples_s"][-1]
            bent = [level_mesh(bundle, k, part_ids, roots, sample=sample) for k in range(count)]
            bottom, top = bounds([m for chain in (meshes, bent) for row in chain for m in row])
            across = 1.14 * max(float(np.max((top - bottom)[np.array(SIDES[near]) == 0])), 1e-8)
            span = max(float(np.linalg.norm(top - bottom) * .57), .0001)
            for moving in (False, True):
                for k in range(count):
                    scene = [gpu.upload(m) for m in bent[k]] if moving else batches[k]
                    stage = f"Test at {sample:g} s" if moving else "Rest"
                    take(beauty, f"{stage}   /   level {k}   /   {side['levels'][k]['triangles']} triangles",
                         {"kind": "pose" if moving else "side", "side": near, "level": k, "width_m": across,
                          "pose": "test" if moving else "rest", **({"time_s": sample} if moving else {}),
                          **({"from_m": round(switches[k - 1], 4)} if k else {})},
                         scene, SIDES[near], target=(top + bottom) * .5, span=span, width_m=across)
            close_ups = 2 * count
        for k in range(1, 1 if skin_rows else close_ups + 1):
            take(
                beauty,
                f"{near.title()}, level {k}   /   from {switches[k - 1]:.4g} m",
                {"kind": "side", "side": near, "level": k, "width_m": across, "from_m": round(switches[k - 1], 4)},
                batches[k] if near == "bottom" else [*batches[k], ground_batch],
                SIDES[near],
                width_m=across,
            )
        for name in ([] if clay else values):
            field = channels[name]
            slot = 2 * (field["set"] - 1) + "xy".index(field["channel"])
            a, b = field["range"]
            take(
                false_colour,
                f"{name}   /   {a:.4g} - {b:.4g}",
                {"kind": "value", "value": name, "range": [a, b]},
                batches[0],
                OBLIQUE,
                value=(slot, a, b),
            )
        # Render the wind strip by default only for assets that declare wind.
        if any(b["name"] == "wind" for b in side.get("behaviours", [])):
            wind_strip()
        pictures = {
            name: compose(bundle.asset, name, rows, cols, close_ups if name == "sheet.png" else 0, clay=clay)
            for name, rows, cols in zip(PICTURES, (beauty, false_colour, wind), (count if skin_rows else 3, 3, 4))
            if rows or (name == "values.png" and not clay)
        }
    return gpu.info, tiles, pictures
