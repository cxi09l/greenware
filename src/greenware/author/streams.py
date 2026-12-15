"""Random streams: one per name, so each feature of a program draws from its own."""
from __future__ import annotations

import hashlib
from typing import Any


class Streams:
    """`pick = streams(seed)`, then `pick("leaf")` is the leaf stream: a NumPy random Generator.

    Each name's stream depends only on the seed and that name, and asking for a name again continues its
    stream. So a program that draws its branches from "branch" and its leaves from "leaf" can add leaves
    without moving a single branch."""

    def __init__(self, seed: int) -> None:
        if isinstance(seed, bool) or not hasattr(seed, "__index__"):
            raise TypeError(f"streams() takes a whole-number seed, not {seed!r}")
        self.seed = int(seed.__index__())
        self._made: dict[str, Any] = {}

    def __call__(self, name: str):
        if not isinstance(name, str) or not name:
            raise ValueError("a stream is named by a non-empty string, such as 'leaf'")
        if name not in self._made:
            import numpy as np  # only a program that draws needs NumPy; the rest of author/ is plain Python

            digest = hashlib.sha256(name.encode("utf-8")).digest()
            words = [int.from_bytes(digest[i:i + 4], "little") for i in range(0, len(digest), 4)]
            sequence = np.random.SeedSequence([self.seed % 2**64, *words])
            self._made[name] = np.random.Generator(np.random.PCG64(sequence))  # the bit generator is pinned
        return self._made[name]


def streams(seed: int) -> Streams:
    """One random stream per name, from one seed: `pick = streams(p.seed)`, then `pick("branch")`."""
    return Streams(seed)
