"""Attachment point directions in the part's own frame."""
from __future__ import annotations

import numpy as np


def _direction(value, label: str) -> np.ndarray:
    vector = np.asarray(value, dtype=np.float64)
    scale = np.max(np.abs(vector))
    if scale == 0.0:
        raise ValueError(f"{label}= must be a nonzero direction")
    vector = vector / scale
    return vector / np.linalg.norm(vector)


def facing_basis(facing, up) -> np.ndarray:
    """Columns are the new +X, +Y and +Z. Keep the requested front and use the closest perpendicular up."""
    front = _direction(facing, "facing")
    up_hint = _direction(up if up is not None else (0, 0, 1), "up")
    right = np.cross(up_hint, front)
    length = np.linalg.norm(right)
    if length <= 8 * np.finfo(np.float64).eps:
        hint = "give an explicit up= that points away from facing=" if up is None else "choose a different up="
        raise ValueError(f"facing= and up= must not be parallel ({hint})")
    right /= length
    return np.column_stack((right, -front, np.cross(front, right)))
