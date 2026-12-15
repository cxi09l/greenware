"""A contact sheet: each engine's picture side by side, labelled, for a person or a model to compare."""
from __future__ import annotations

from pathlib import Path

TILE = 384


def contact_sheet(items: list[tuple[str, Path | None]], out: Path) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    sheet = Image.new("RGB", (TILE * len(items), TILE + 28), (32, 34, 38))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.load_default(size=18)
    except TypeError:
        font = ImageFont.load_default()
    for i, (label, path) in enumerate(items):
        if path is not None and Path(path).is_file():
            img = Image.open(path).convert("RGB").resize((TILE, TILE), Image.LANCZOS)
            sheet.paste(img, (i * TILE, 28))
        else:
            draw.text((i * TILE + 12, TILE // 2), "no picture", fill=(220, 80, 80), font=font)
        draw.text((i * TILE + 8, 4), label, fill=(230, 230, 230), font=font)
    sheet.save(out)
    return out
