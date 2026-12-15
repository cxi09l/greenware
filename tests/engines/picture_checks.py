"""Two checks on the painted crate's matrix picture (PAINTED_CRATE in test_authored_materials_engines.py).

Both read the picture the matrix draws for that program: its camera is fixed in the asset's frame, so the crate's
top face falls in the same place in every engine's picture (to about a pixel). Each check first makes sure the
places it reads hold the colour they should, so a changed camera fails loudly instead of measuring the wrong spot.

- `mask_honoured`: the emblem's alpha mask is used. Where the mask is 0, its texture is black; if the mask were
  ignored, a black square would sit around the yellow frame and fill its hole. So the band just outside the frame
  and the middle of the hole must show the crate or the background, not black. The hole hangs below the crate,
  over the background, so on a black background (Unreal's) the check cannot tell and says so.
- `map_honoured`: the metal-and-roughness picture is used. On the top face, one blue quadrant is smooth metal and
  the other rough non-metal; with the map ignored they are one material, lit alike. Their brightness must differ
  clearly more than two spots inside one quadrant do.
"""
from __future__ import annotations

from collections import deque

import numpy as np

# Centres of the top face's two blue quadrants, as fractions of the picture's width and height: the back one
# (smooth metal under the map) and the front one (rough non-metal). Measured on the five engines' pictures.
BLUE_BACK = (273 / 512, 108 / 512)
BLUE_FRONT = (220 / 512, 168 / 512)
# Two spots inside the back blue quadrant, along its long side, for how much one material varies across the face.
BLUE_BACK_SPOTS = ((255 / 512, 104 / 512), (291 / 512, 113 / 512))


def _rgb(picture) -> np.ndarray:
    from PIL import Image

    if isinstance(picture, np.ndarray):
        return picture.astype(np.int16)[..., :3]
    with Image.open(picture) as img:
        return np.asarray(img.convert("RGB"), dtype=np.int16)


def _window(rgb: np.ndarray, at: tuple[float, float], half: float = 6 / 512) -> np.ndarray:
    h, w = rgb.shape[:2]
    x, y, r = round(at[0] * w), round(at[1] * h), max(1, round(half * w))
    return rgb[y - r:y + r + 1, x - r:x + r + 1].reshape(-1, 3)


def _blue(px: np.ndarray) -> np.ndarray:
    r, g, b = px[:, 0], px[:, 1], px[:, 2]
    return (b - r > 30) & (b - g > 20) & (b > 40)


def _brightness(px: np.ndarray) -> float:
    return float(px.sum(axis=1).mean())


def _apart(a: float, b: float) -> float:
    """How far apart two brightnesses are, as a fraction of the brighter."""
    return abs(a - b) / max(a, b, 1e-9)


def map_honoured(picture, *, min_ratio: float = 2.0) -> dict:
    """The two blue quadrants on the top face differ clearly: by `min_ratio` times or more what two spots in one
    quadrant differ by, and by at least 10 %. Returns the measures, with `ok`."""
    rgb = _rgb(picture)
    back, front = _window(rgb, BLUE_BACK), _window(rgb, BLUE_FRONT)
    spots = [_window(rgb, at, 4 / 512) for at in BLUE_BACK_SPOTS]
    placed = min(float(_blue(p).mean()) for p in (back, front, *spots))
    pair = _apart(_brightness(back), _brightness(front))
    within = _apart(*(_brightness(s) for s in spots))
    ratio = pair / max(within, 1e-3)
    return {"ok": placed >= 0.9 and pair >= 0.10 and ratio >= min_ratio, "placed": round(placed, 3),
            "blue_pair_apart": round(pair, 3), "within_quadrant_apart": round(within, 3), "ratio": round(ratio, 2),
            "back": _window(rgb, BLUE_BACK).mean(axis=0).round().astype(int).tolist(),
            "front": front.mean(axis=0).round().astype(int).tolist()}


def _components(mask: np.ndarray) -> list[np.ndarray]:
    """Each 4-connected region of the mask, as an array of (y, x)."""
    seen = np.zeros(mask.shape, dtype=bool)
    h, w = mask.shape
    out = []
    for y0, x0 in zip(*np.nonzero(mask)):
        if seen[y0, x0]:
            continue
        seen[y0, x0] = True
        queue, pts = deque([(y0, x0)]), []
        while queue:
            y, x = queue.popleft()
            pts.append((y, x))
            for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= yy < h and 0 <= xx < w and mask[yy, xx] and not seen[yy, xx]:
                    seen[yy, xx] = True
                    queue.append((yy, xx))
        out.append(np.array(pts))
    return out


def mask_honoured(picture, *, black: int = 25, max_black: float = 0.10) -> dict:
    """No black square around the emblem's yellow frame, and no black in its hole. The frame is the lowest yellow
    region in the picture (the brass handle is above it). Returns the measures, with `ok`."""
    rgb = _rgb(picture)
    corners = np.concatenate([_window(rgb, at, 8 / 512) for at in ((0.03, 0.03), (0.97, 0.03), (0.03, 0.97),
                                                                     (0.97, 0.97))])
    if int(corners.max(axis=1).mean()) < black:
        # The hole and much of the band fall on the background: black there cannot be told from an ignored mask.
        return {"ok": False, "reason": "the background is black, so this check cannot tell",
                "background": corners.mean(axis=0).round().astype(int).tolist()}
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    yellow = (r - b > 55) & (g - b > 40) & (r > 100) & (g > 85)
    regions = [c for c in _components(yellow) if len(c) >= 40]
    if not regions:
        return {"ok": False, "reason": "no yellow frame found"}
    frame = max(regions, key=lambda c: c[:, 0].mean())
    (y0, x0), (y1, x1) = frame.min(axis=0), frame.max(axis=0)
    cy, cx, hh, hw = (y0 + y1) / 2, (x0 + x1) / 2, (y1 - y0) / 2, (x1 - x0) / 2
    dark = rgb.max(axis=2) < black
    # The hole is the middle 20 of the frame's 44 texels; read the middle quarter of the frame's box.
    hole = dark[round(cy - hh / 4):round(cy + hh / 4) + 1, round(cx - hw / 4):round(cx + hw / 4) + 1]
    # Where the mask is 0 outside the frame, a band 10/44 of the frame's size wide on each side; read most of it.
    gy, gx = max(2, round(hh * 0.05)), max(2, round(hw * 0.05))
    py, px = round(hh * 2 * 10 / 44 * 0.8), round(hw * 2 * 10 / 44 * 0.8)
    oy0, oy1, ox0, ox1 = y0 - gy - py, y1 + gy + py, x0 - gx - px, x1 + gx + px
    inner = np.zeros(dark.shape, dtype=bool)
    inner[y0 - gy:y1 + gy + 1, x0 - gx:x1 + gx + 1] = True
    band = np.zeros(dark.shape, dtype=bool)
    band[max(oy0, 0):oy1 + 1, max(ox0, 0):ox1 + 1] = True
    band &= ~inner
    hole_black, band_black = float(hole.mean()), float(dark[band].mean())
    return {"ok": hole_black <= max_black and band_black <= max_black, "frame_px": len(frame),
            "frame_box": [int(x0), int(y0), int(x1), int(y1)], "hole_black": round(hole_black, 3),
            "band_black": round(band_black, 3)}
