"""How a part moves rigidly: a slide along an axis or a hinge about one, each with its limits.

The axis is in the part's own frame, the frame its `at` and `turn` give it. A slide travels along the axis
from the part's place; a hinge turns about the axis through the part's origin, so a door hinges at its edge
when its shape is drawn off-centre with the shape's own `at=`. The limits hold 0, the pose as drawn."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

NAMED_AXES = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}


def _axis(axis: Any) -> list[float]:
    if isinstance(axis, str):
        sign, name = (-1.0, axis[1:]) if axis.startswith("-") else (1.0, axis.removeprefix("+"))
        if name not in NAMED_AXES:
            raise ValueError(f"axis is 'x', 'y' or 'z' (with + or -), or a vector (x, y, z), not {axis!r}")
        return [sign * c + 0.0 for c in NAMED_AXES[name]]
    v = [float(c) for c in (axis.tolist() if hasattr(axis, "tolist") else axis)]
    # Written out, not sum(): Python 3.12 made sum() of floats compensated, so it can differ in the last bit
    # from 3.11's, and the axis is stored in full, in the parts record and in the fingerprinted sidecar.
    ok = len(v) == 3 and all(map(math.isfinite, v))
    length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) if ok else 0.0
    if not length > 1e-9:
        raise ValueError("an axis vector needs three finite numbers, not all 0")
    return [c / length for c in v]


def _limits(pair: Any, what: str, unit: str) -> list[float]:
    lo, hi = (float(x) for x in pair)
    if not (math.isfinite(lo) and math.isfinite(hi) and lo < hi):
        raise ValueError(f"{what} is (low, high) in {unit}, with low below high")
    if not lo <= 0.0 <= hi:
        raise ValueError(f"{what} must hold 0, the part's place as drawn: ({lo}, {hi}) does not")
    return [lo, hi]


@dataclass(frozen=True)
class Moves:
    kind: str  # "slide" or "hinge"
    axis: list[float]  # a unit vector in the part's own frame
    limits: list[float]  # metres for a slide, degrees for a hinge

    def to_record(self) -> dict[str, Any]:
        return {"kind": self.kind, "axis": list(self.axis), "limits": list(self.limits)}


def slide(axis: Any, travel: Any) -> Moves:
    """The part slides along `axis`, from `travel[0]` to `travel[1]` metres from its place."""
    return Moves("slide", _axis(axis), _limits(travel, "travel", "metres"))


def hinge(axis: Any, angle: Any) -> Moves:
    """The part turns about `axis` through its origin, from `angle[0]` to `angle[1]` degrees, by the right-hand
    rule in the program's frame."""
    return Moves("hinge", _axis(axis), _limits(angle, "angle", "degrees"))
