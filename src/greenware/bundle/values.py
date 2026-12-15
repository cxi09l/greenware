"""Two named values per UV set. Only a level slide may extend the layout into set 4."""
from __future__ import annotations

from greenware.errors import GreenwareError

GREENWARE_VALUES = ("phase", "kind", "part")  # `dry` is a program's own value since M1-08 (spec)
SETS = (1, 2, 3)
SLIDE = ("slide.x", "slide.y", "slide.z")  # dots are outside the alphabet of authored names
SLIDE_SETS = (*SETS, 4)
# `kind`, one table in every asset: 0 made (and any part without a growing kind),
# 1 stem (stems and tubes), 2 leaf (ribbons). Like `phase`, it is stored only when the asset declares
# behaviour("wind").
KINDS = ("made", "stem", "leaf")


def layout(names: set[str]) -> dict[str, dict]:
    slide = [n for n in SLIDE if n in names]
    # Append the displacement after existing values so a shader's earlier inputs do not move.
    ordered = [n for n in GREENWARE_VALUES if n in names] + sorted(names.difference(GREENWARE_VALUES, SLIDE)) + slide
    sets = SLIDE_SETS if slide else SETS
    if len(ordered) > 2 * len(sets):
        raise GreenwareError(
            "TOO_MANY_VALUES",
            f"{len(ordered)} named values; at most {2 * len(sets)} fit in TEXCOORD_1 to TEXCOORD_{sets[-1]}"
            + (" including three for level_slide" if slide else ""),
            "drop or combine named values" + (" or leave out behaviour('level_slide')"
                                             if slide and len(ordered) - len(slide) <= 2 * len(SETS) else ""),
        )
    return {n: {"set": sets[i // 2], "channel": "xy"[i % 2]} for i, n in enumerate(ordered)}
