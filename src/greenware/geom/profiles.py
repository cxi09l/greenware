"""Pure-NumPy 2D section profiles for loft() and sweep()."""
from __future__ import annotations

import math

import numpy as np


def profile_rect(width: float, height: float, *, bevel: float = 0.0) -> np.ndarray:
    """Counter-clockwise 2D rectangle (or chamfered octagon when `bevel > 0`), centred on (0, 0)."""
    w, h, b = float(width), float(height), float(bevel)
    if not (w > 0 and h > 0):
        raise ValueError("profile_rect width and height must be greater than 0")
    if b < 0 or b >= min(w, h) / 2.0:
        raise ValueError("profile_rect bevel must be >= 0 and less than half the smaller side")
    hw, hh = w / 2.0, h / 2.0
    if b == 0.0:
        return np.array([(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)], dtype=np.float64)
    return np.array([
        (-hw + b, -hh), (hw - b, -hh),
        (hw, -hh + b), (hw, hh - b),
        (hw - b, hh), (-hw + b, hh),
        (-hw, hh - b), (-hw, -hh + b),
    ], dtype=np.float64)


def profile_rounded_rect(width: float, height: float, radius: float, *, corner_steps: int = 4) -> np.ndarray:
    """Counter-clockwise 2D rounded rectangle centred on (0, 0)."""
    w, h, r = float(width), float(height), float(radius)
    if not (w > 0 and h > 0):
        raise ValueError("profile_rounded_rect width and height must be greater than 0")
    if not (0.0 < r < min(w, h) / 2.0):
        raise ValueError("profile_rounded_rect radius must be > 0 and less than half the smaller side")
    if corner_steps < 1:
        raise ValueError("profile_rounded_rect corner_steps must be at least 1")
    hw, hh = w / 2.0 - r, h / 2.0 - r
    corners = [
        ((hw, -hh), -math.pi / 2.0, 0.0),
        ((hw, hh), 0.0, math.pi / 2.0),
        ((-hw, hh), math.pi / 2.0, math.pi),
        ((-hw, -hh), math.pi, 1.5 * math.pi),
    ]
    pts = []
    for (cx, cy), a0, a1 in corners:
        for a in np.linspace(a0, a1, corner_steps + 1):
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return np.array(pts, dtype=np.float64)


def profile_circle(radius: float, *, sides: int = 24) -> np.ndarray:
    """Counter-clockwise 2D circle polygon centred on (0, 0)."""
    r = float(radius)
    if not r > 0:
        raise ValueError("profile_circle radius must be greater than 0")
    if sides < 3:
        raise ValueError("profile_circle sides must be at least 3")
    ang = np.linspace(0.0, 2.0 * math.pi, sides, endpoint=False)
    return np.column_stack([r * np.cos(ang), r * np.sin(ang)])
