"""Each bone's frame in the asset at rest, in the program's frame (M0-20). A bone's own +Z runs along it."""
from __future__ import annotations

import numpy as np

from greenware.author.bones import local_frame


def bone_frames(record) -> dict[str, np.ndarray]:
    """Each bone's 4x4 frame in the asset at rest, by name, from the record alone."""
    out: dict[str, np.ndarray] = {}
    lengths: dict[str, float] = {}
    for b in record.bones or []:
        local = np.asarray(local_frame(b.at, b.toward, lengths[b.on] if b.on else 0.0), dtype=np.float64)
        out[b.name] = out[b.on] @ local if b.on else local
        lengths[b.name] = float(b.length)
    return out


def tail(frame: np.ndarray, length: float) -> np.ndarray:
    """The far end of a bone of this length with this frame."""
    return frame[:3, 3] + frame[:3, 2] * float(length)
