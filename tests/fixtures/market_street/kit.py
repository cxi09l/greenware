"""The review's kit (reviews/claude-code-fable, market_street.gw.py): a house and a street lamp, drawn into an asset."""
from greenware import box, cut, cylinder


def house(a, name, at, width=6.0, depth=5.0, height=3.0):
    x, y, _ = at
    walls = a.part(cut(box(width, depth, height), box(width - 0.4, depth - 0.4, height - 0.2, at=(0, 0, -0.11)),
                       box(1.0, 0.6, 2.0, at=(0, -depth / 2, -height / 2 + 1.0)),
                       box(1.2, 0.6, 1.0, at=(width / 4, -depth / 2, 0.3))),
                   group=f"{name}_walls", material="plaster", at=(x, y, height / 2))
    a.part(box(width + 0.4, depth + 0.4, 0.25), group=f"{name}_roof", material="roof", on=walls,
           at=(0, 0, height / 2 + 0.125))
    return walls


def lamp(a, name, at, height=3.2):
    x, y, _ = at
    base = a.part(cylinder(0.14, 0.25), group=f"{name}_base", material="metal", at=(x, y, 0))
    pole = a.part(cylinder(0.05, height - 0.25), group=f"{name}_pole", material="metal", on=base, at=(0, 0, 0.25))
    a.part(box(0.22, 0.22, 0.30), group=f"{name}_lantern", material="metal", on=pole, at=(0, -0.5, height - 0.5))
    return base
