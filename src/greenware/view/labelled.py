"""One labelled sheet from drawn views: where each view sits, its label under it, and the PNG.

Labels are drawn in a real font that keeps every character of a name, the underscore included. A label wider than
its view wraps onto more lines; no character is dropped. `layout` is apart from `compose`, so another arrangement can
replace it without touching the drawing.

Pillow's own font draws only plain Latin letters. A label with other characters, Vietnamese marks for one, is drawn
in the first font on this machine that has them all (see FALLBACK_FONTS). Nothing is downloaded. A character no font
here has is drawn as a box, and `missing` names it, so the caller can say so.
"""
from __future__ import annotations

import math
import os
import unicodedata
from functools import lru_cache
from io import BytesIO
from pathlib import Path

GAP = 6
LINE = 18  # one line of label text
FONT_PX = 14
FOOTER = 64
TRIAD_HEIGHT = 49  # the compass's share of the footer, above the ruler
PER_ROW = 3
MIN_WIDTH = 200  # room for the header on a sheet of one small view
MAX_SHEET_PIXELS = 2_400_000
BACKGROUND, TEXT = (27, 31, 34), (231, 237, 239)

# Fonts the platforms ship, by file name, in the order they are tried. Each covers Latin with Vietnamese marks; the
# last few cover Chinese and Japanese too.
FALLBACK_FONTS = ("arial.ttf", "Arial.ttf", "segoeui.ttf", "DejaVuSans.ttf", "NotoSans-Regular.ttf",
                  "LiberationSans-Regular.ttf", "Arial Unicode.ttf", "msyh.ttc", "NotoSansCJK-Regular.ttc",
                  "PingFang.ttc")
FONT_FOLDERS = (Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", Path("/usr/share/fonts"),
                Path("/usr/local/share/fonts"), Path("/System/Library/Fonts"), Path("/Library/Fonts"))


@lru_cache(maxsize=1)
def font():
    from PIL import ImageFont

    return ImageFont.load_default(size=FONT_PX)


@lru_cache(maxsize=1)
def _fallbacks() -> tuple:
    """The fallback fonts found on this machine, in FALLBACK_FONTS's order."""
    from PIL import ImageFont

    found = {}
    for folder in FONT_FOLDERS:
        if not folder.is_dir():
            continue
        try:
            files = folder.iterdir() if folder == FONT_FOLDERS[0] else folder.rglob("*")
            for path in files:
                if path.name in FALLBACK_FONTS and path.name not in found:
                    found[path.name] = path
        except OSError:
            continue
    faces = []
    for name in FALLBACK_FONTS:
        if name in found:
            try:
                faces.append(ImageFont.truetype(str(found[name]), FONT_PX))
            except OSError:
                continue
    return tuple(faces)


def _drawn(face, character: str) -> bytes:
    from PIL import Image, ImageDraw

    image = Image.new("L", (3 * FONT_PX, 2 * FONT_PX))
    ImageDraw.Draw(image).text((FONT_PX // 2, 2), character, font=face, fill=255)
    return image.tobytes()


@lru_cache(maxsize=4096)
def _has(face, character: str) -> bool:
    """Whether the font has a glyph for the character: it draws it otherwise than it draws a character no font has."""
    if character.isspace() or (ord(character) < 128 and character.isprintable()):
        return True  # every font here has plain ASCII
    return _drawn(face, character) not in (_drawn(face, "\ue000"), _drawn(face, "\U0010fffd"))


def text_for_drawing(text: str) -> str:
    """The text as it is drawn: composed, so a letter and its marks are one character where Unicode has one."""
    return unicodedata.normalize("NFC", text)


@lru_cache(maxsize=512)
def face_for(text: str):
    """The font a label is drawn in: Pillow's own when it has every character, else the first fallback that has
    them all, else the one that has the most."""
    text = text_for_drawing(text)
    if all(_has(font(), c) for c in text):
        return font()
    best, fewest = font(), sum(not _has(font(), c) for c in text)
    for face in _fallbacks():
        lacking = sum(not _has(face, c) for c in text)
        if lacking == 0:
            return face
        if lacking < fewest:
            best, fewest = face, lacking
    return best


def missing(text: str) -> list[str]:
    """The characters of the text that the font it is drawn in does not have, each once."""
    text = text_for_drawing(text)
    face = face_for(text)
    return list(dict.fromkeys(c for c in text if not _has(face, c)))


def wrapped(text: str, width: int) -> list[str]:
    """The text on as many lines as `width` pixels needs. It breaks at a space when it can, inside a word when it
    must, and keeps every character but the spaces it breaks at."""
    text = text_for_drawing(text)
    face, lines, line = face_for(text), [], ""
    for word in text.split(" "):
        trial = f"{line} {word}" if line else word
        if face.getlength(trial) <= width:
            line = trial
            continue
        if line:
            lines.append(line)
        line = ""
        for letter in word:
            if line and face.getlength(line + letter) > width:
                lines.append(line)
                line = ""
            line += letter
    lines.append(line)
    return lines


def layout(sizes: list[list[int]], labels: list[str], header: str, grid: list[int] | None = None,
           *, decorated: bool = False) -> dict:
    """Rows of up to three views, each with its label under it, below a header. Returns the sheet's size, each
    view's rectangle [x0, y0, x1, y1] on it, and the lines of each label and of the header."""
    if grid is None:
        columns = PER_ROW
        count = math.ceil(len(sizes) / columns)
        widths = None
    else:
        count, columns = grid
        widest = max(size[0] for size in sizes)
        widths = [max((sizes[i][0] for i in range(col, len(sizes), columns)), default=widest)
                  for col in range(columns)]
    rows = [list(range(row * columns, min((row + 1) * columns, len(sizes)))) for row in range(count)]
    width = max(MIN_WIDTH, (sum(widths) + columns * GAP if widths is not None else
                           max(sum(sizes[i][0] + GAP for i in row) for row in rows)) + GAP)
    header_lines = wrapped(header, width - 2 * GAP - 6)
    label_lines = [wrapped(label, sizes[i][0] - 6) for i, label in enumerate(labels)]
    y = 10 + len(header_lines) * LINE + GAP
    rectangles = [None] * len(sizes)
    for row in rows:
        x = GAP
        for col, i in enumerate(row):
            rectangles[i] = [x, y, x + sizes[i][0], y + sizes[i][1]]
            x += (sizes[i][0] if widths is None else widths[col]) + GAP
        y += max((sizes[i][1] for i in row), default=max(size[1] for size in sizes))
        y += 6 + max((len(label_lines[i]) for i in row), default=1) * LINE + GAP
        if decorated:
            y += FOOTER
    return {"size": [width, y], "rectangles": rectangles, "labels": label_lines, "header": header_lines,
            "faces": [face_for(label) for label in labels], "header_face": face_for(header)}


def image_tokens(size: list[int]) -> int:
    """About how many tokens a model spends to read a picture of this size."""
    return math.ceil(size[0] / 28) * math.ceil(size[1] / 28)


def largest_square(labels: list[str], header: str, floor: int, ceiling: int,
                   grid: list[int] | None = None, *, decorated: bool = False) -> int | None:
    """Largest square cell under the cap. At a wrap threshold a wider label can take fewer lines."""
    rows, cols = grid if grid is not None else (math.ceil(len(labels) / PER_ROW), min(PER_ROW, len(labels)))
    upper = min(ceiling, math.isqrt(MAX_SHEET_PIXELS // (rows * cols)))
    for side in range(upper, floor - 1, -1):
        width, height = layout([[side, side]] * len(labels), labels, header, grid, decorated=decorated)["size"]
        if width * height <= MAX_SHEET_PIXELS:
            return side
    return None


def _scale_label(metres: float) -> str:
    if metres >= 1000:
        return f"{metres / 1000:g} km"
    if metres < 1e-6:
        return f"{metres * 1e9:g} nm"
    if metres < 0.001:
        return f"{metres * 1e6:g} µm"
    if metres < 0.01:
        return f"{metres * 1000:g} mm"
    if metres < 1:
        return f"{metres * 100:g} cm"
    return f"{metres:g} m"


@lru_cache(maxsize=1)
def _stacked_font():
    from PIL import ImageFont

    return ImageFont.load_default(size=10)


def _caption_fits(label: str, width: int, pixels: int, *, stacked: bool = False) -> bool:
    if stacked:
        left, _, right, _ = _stacked_font().getbbox(label, anchor="mm", stroke_width=1)
        return width / 2 + left >= 2 and width / 2 + right <= width - 2
    left, _, _, _ = face_for(label).getbbox(label, anchor="rm", stroke_width=1)
    return width - 10 - pixels + left >= 2


def _scale(view: dict) -> tuple[float, int]:
    """A metre where legible, otherwise a 1/2/5 ruler with room for its full caption."""
    width, height = view["size"]
    pixels_per_metre = height / view["ortho_height"]
    available = width - 12

    one_metre = round(pixels_per_metre)
    if 8 <= one_metre <= available and any(
        _caption_fits("1 m", width, one_metre, stacked=stacked) for stacked in (False, True)
    ):
        return 1.0, one_metre
    decade = math.floor(math.log10(available / pixels_per_metre))
    for stacked in (False, True):
        for exponent in range(decade, decade - 3, -1):
            for multiplier in (5, 2, 1):
                metres = multiplier * 10.0 ** exponent
                pixels = round(metres * pixels_per_metre)
                if 8 <= pixels <= available and _caption_fits(_scale_label(metres), width, pixels, stacked=stacked):
                    return metres, pixels
    return width / pixels_per_metre, 0


def _footer(view: dict):
    """A camera-facing axis marker and measured scale outside the asset viewport."""
    from PIL import Image, ImageDraw

    from greenware.view.compass import draw_compass

    width = view["size"][0]
    image = Image.new("RGB", (width, FOOTER), BACKGROUND)
    draw_compass(image, view)
    if "ortho_height" not in view:
        return image

    draw = ImageDraw.Draw(image)
    ink, edge = (245, 248, 249), (7, 10, 13)
    metres, length_px = _scale(view)
    label = _scale_label(metres)
    stacked = not _caption_fits(label, width, length_px)
    x0, x1, y = width - 6 - length_px, width - 6, FOOTER - (4 if stacked else 7)
    if length_px == 0:
        # At an extreme magnification use the viewport's width as text, without implying it is a ruler.
        label = _scale_label(float(f"{metres:.2g}")) + " wide"
        draw.text((width / 2, FOOTER - 8), label, anchor="mm", font=_stacked_font(), fill=ink)
        return image
    for fill, thickness in ((edge, 3), (ink, 1)):
        draw.line((x0, y, x1, y), fill=fill, width=thickness)
        for x in (x0, x1):
            draw.line((x, y - 3, x, y + 3), fill=fill, width=thickness)
    if stacked:
        draw.text((width / 2, FOOTER - 12), label, anchor="mm", font=_stacked_font(), fill=ink, stroke_width=1,
                  stroke_fill=edge)
    else:
        draw.text((x0 - 4, y), label, anchor="rm", font=face_for(label), fill=ink, stroke_width=1, stroke_fill=edge)
    return image


def png(image, text: str) -> bytes:
    from PIL import PngImagePlugin

    data, info = BytesIO(), PngImagePlugin.PngInfo()
    info.add_text("Greenware", text)
    image.save(data, "PNG", pnginfo=info, compress_level=3)
    return data.getvalue()


def compose(pictures, plan: dict, views: list[dict] | None = None):
    """The sheet as an image: each drawn view at its rectangle, its label's lines under it, the header on top."""
    from PIL import Image, ImageDraw

    sheet = Image.new("RGB", tuple(plan["size"]), BACKGROUND)
    draw = ImageDraw.Draw(sheet)
    header_face = plan.get("header_face", font())
    for n, line in enumerate(plan["header"]):
        draw.text((GAP + 3, 8 + n * LINE), line, font=header_face, fill=TEXT)
    faces = plan.get("faces", [font()] * len(pictures))
    cells = zip(pictures, plan["rectangles"], plan["labels"], faces)
    for i, (picture, (x0, y0, _, y1), lines, face) in enumerate(cells):
        sheet.paste(picture, (x0, y0))
        for n, line in enumerate(lines):
            draw.text((x0 + 3, y1 + 4 + n * LINE), line, font=face, fill=TEXT)
        if views is not None:
            sheet.paste(_footer(views[i]), (x0, y1 + 6 + len(lines) * LINE))
    return sheet
