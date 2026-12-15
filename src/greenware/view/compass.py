"""Draw the camera's orientation in the asset's right-handed, Z-up world."""
from __future__ import annotations

from functools import lru_cache
import math
from typing import NamedTuple

import numpy as np

from greenware.view.camera import axes

FACES = (("left", "right"), ("front", "back"), ("bottom", "top"))
FILLS = ((139, 70, 72), (53, 104, 78), (65, 88, 135))
EDGE = (222, 229, 233)


def _signed(axis: int, value: float) -> str:
    return ("+" if value > 0 else "-") + "XYZ"[axis]


def _degrees(value: float) -> str:
    # A small but visible roll or off-axis camera must not read as exactly zero.
    value = abs(value)
    if 0.00001 < value < 0.95:
        return f"{value:.1f}°" if value >= 0.1 else "<0.1°"
    return f"{value:.0f}°"


class CameraCaption(NamedTuple):
    title: str
    projection: str
    detail: str
    compact: str
    direction: str
    readings: tuple[str, str]
    roll: str = ""


def _turn(angle: float) -> str:
    return f"{_degrees(angle)} {'CW' if angle > 0 else 'CCW'}"


def _camera_text(view, right, up, toward) -> CameraCaption:
    """Full and compact text for the same pose. Angles describe the eye relative to the target."""
    projection = "Ortho" if "ortho_height" in view else "Perspective"
    horizontal = math.hypot(toward[0], toward[1])
    dominant = int(np.argmax(np.abs(toward)))
    face = FACES[dominant][int(toward[dominant] > 0)]
    if math.hypot(*(toward[i] for i in range(3) if i != dominant)) < 1e-7:
        title = "From " + face
        screen = []
        for vector in (right, up):
            axis = int(np.argmax(np.abs(vector)))
            screen.append(_signed(axis, vector[axis]) if abs(vector[axis]) > 1 - 1e-8 else None)
        if all(screen):
            detail = f"Screen right {screen[0]}  ·  up {screen[1]}"
            readings = (f"R {screen[0]}", f"U {screen[1]}")
            compact = "   ".join(readings)
        else:
            reference = 1 if dominant == 2 else 2
            angle = math.degrees(math.atan2(right[reference], up[reference]))
            turn = "CW" if angle > 0 else "CCW"
            axis = "+" + "XYZ"[reference]
            detail = f"{axis} leans {_degrees(angle)} {turn} from screen up"
            readings = (axis, _turn(angle).replace(" ", ""))
            compact = f"{_degrees(angle)} {turn}"
        return CameraCaption(title, projection, detail, compact, _signed(dominant, toward[dominant]), readings)

    # Work from the nearest horizontal face, keeping the side angle at most 45 degrees.
    base = 1 if abs(toward[1]) + 1e-12 >= abs(toward[0]) else 0
    side = 1 - base
    primary = FACES[base][int(toward[base] > 0)]
    secondary = FACES[side][int(toward[side] > 0)]
    yaw = math.degrees(math.atan2(abs(toward[side]), abs(toward[base])))
    elevation = math.degrees(math.atan2(toward[2], horizontal))
    above = "above" if elevation >= 0 else "below"
    heading = primary + ("-" + secondary if yaw > 1e-5 else "")
    from_axis = _signed(base, toward[base])
    towards = f"{_degrees(yaw)} to {_signed(side, toward[side])}" if yaw > 1e-5 else "on axis"
    height = f"{_degrees(elevation)} {above}" if abs(elevation) > 1e-5 else "level"
    if abs(elevation) > 1e-5:
        height += " (" + _signed(2, toward[2]) + ")"
    detail = f"{from_axis} {primary}  ·  {towards}  ·  {height}"
    compact = f"{from_axis}  {_degrees(yaw)}{secondary[:1].upper()}  {_degrees(elevation)}{'U' if elevation>=0 else 'D'}"
    readings = (_degrees(yaw) + (_signed(side, toward[side]) if yaw > 1e-5 else ""),
                _degrees(elevation) + (_signed(2, toward[2]) if abs(elevation) > 1e-5 else ""))
    angle = math.degrees(math.atan2(right[2], up[2]))
    roll = _turn(angle) if abs(angle) > 1e-5 else ""
    return CameraCaption("From " + heading, projection, detail, compact, from_axis, readings, roll)


@lru_cache(maxsize=12)
def _font(size):
    from PIL import ImageFont
    return ImageFont.load_default(size=size)


def draw_compass(image, view):
    """Draw in the 49 pixels above the independent ruler. Leave all asset pixels untouched."""
    from PIL import Image, ImageDraw

    width = image.width
    right, up, toward = axes(view["eye"], view["target"], view["up"])
    size = 31 if width < 120 else 47
    zoom = 3
    icon = Image.new("RGB", (size * zoom, size * zoom), image.getpixel((0, 0)))
    ink = ImageDraw.Draw(icon)
    basis = np.array([right, -up])
    extent = np.abs(basis).sum(axis=1).max()
    scale = (size - 5) * zoom / (2 * extent)
    centre = np.full(2, (size - 1) * zoom / 2)

    def project(point):
        return tuple(centre + scale * (basis @ point))

    for axis in np.argsort(abs(toward)):
        if abs(toward[axis]) < 1e-8:
            continue
        side = 1 if toward[axis] > 0 else -1
        face = np.eye(3)[axis] * side
        other = [i for i in range(3) if i != axis]
        corners = []
        for first, second in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            v = face.copy()
            v[other] = first, second
            corners.append(project(v))
        ink.polygon(corners, fill=FILLS[axis], outline=EDGE, width=zoom)
        # Keep each sign inside its own face, even on rolled cameras or near an edge-on view.
        label = _signed(axis, side)
        label_font = _font((9 if size < 40 else 11) * zoom)
        x, y = project(face)
        left, top, right_px, bottom = ink.textbbox((x, y), label, font=label_font, anchor="mm")
        def inside(px, py):
            signs = [(b[0]-a[0])*(py-a[1])-(b[1]-a[1])*(px-a[0]) for a,b in zip(corners,corners[1:]+corners[:1])]
            return min(signs) >= 0 or max(signs) <= 0
        if all(inside(px, py) for px in (left-zoom,right_px+zoom) for py in (top-zoom,bottom+zoom)):
            ink.text((x, y), label, fill="white", font=label_font, anchor="mm")
    image.paste(icon.resize((size, size), Image.Resampling.LANCZOS), (1, 1))
    draw = ImageDraw.Draw(image)
    text = _camera_text(view, right, up, toward)
    x = size + (2 if width < 120 else 6)
    available = width - x - 2
    lens = text.projection[0]

    def line(y, variants, size, color, minimum=None):
        for candidate in variants:
            for font_size in range(size, (minimum or size) - 1, -1):
                face = _font(font_size)
                if draw.textlength(candidate, font=face) <= available:
                    draw.text((x, y), candidate, fill=color, font=face, anchor="lt")
                    return

    if width < 160:
        # The signed readout remains usable even when a projected cube face is too thin to label.
        # The two rows are yaw then pitch, or screen axes for an exactly axial camera.
        line(2, [f"{text.direction} {lens}"], 10, "white", minimum=8)
        for y, reading in zip((14, 26), text.readings):
            line(y, [reading], 10, EDGE, minimum=7)
        if text.roll:
            if width < 120:
                x, available = 2, width - 4
            line(38, [f"+Z {text.roll}"], 9, EDGE)
    else:
        heading_size, detail_size = (18, 15) if width >= 320 else (15, 12)
        line(3, [f"{text.title}  ·  {text.projection}", f"{text.title}  ·  {lens}", f"{text.direction} {lens}"],
             heading_size, "white")
        if text.roll:
            readings = " ".join((text.direction, *text.readings))
            line(23, [text.detail, readings], detail_size, EDGE, minimum=9)
            line(39, [f"+Z leans {text.roll} from screen up", f"+Z {text.roll}"], 9, EDGE)
        else:
            line(26, [text.detail, text.compact], detail_size, EDGE)
