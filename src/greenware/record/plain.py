"""What a parameter's value can be, beyond being JSON: what every later step can read, hash and write again."""
from __future__ import annotations

import math
from typing import Any

from greenware.record.limits import LIMITS


def plain_fault(value: Any, *, finite: bool, deep: int = LIMITS["param_depth"]) -> str | None:
    """Why plain JSON data cannot be kept, as words to follow its name, or None when it can. With `finite`, no number
    may be NaN or infinity."""
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            return "holds text with half a character in it (a lone surrogate)"
        return None
    if isinstance(value, float):
        return "holds a number that is not finite" if finite and not math.isfinite(value) else None
    if not isinstance(value, (dict, list)):
        return None
    if not deep:
        return f"is nested more than {LIMITS['param_depth']} deep"
    inside = (*value, *value.values()) if isinstance(value, dict) else value
    return next((fault for v in inside if (fault := plain_fault(v, finite=finite, deep=deep - 1))), None)
