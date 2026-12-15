# /// script
# dependencies = ["numpy"]
# ///
"""The review's market street as it was written there: houses, lamps and a road as one asset of 53 parts, merged into
one mesh. Kept to compare with market_street.scene.gw.py, which places three assets instead."""
from greenware import Asset, box

from kit import house, lamp

PARAMS = {"houses": 8, "lamps": 12, "spacing": 8.0}


def build(p):
    a = Asset("market_street")
    length = p.houses / 2 * p.spacing
    a.part(box(12.0, length + 8, 0.2), group="road", material="stone", at=(0, 0, -0.1))
    for i in range(p.houses):
        side = -1 if i % 2 else 1
        house(a, f"house{i}", (side * 9.0, (i // 2) * p.spacing - length / 2 + 4, 0))
    for i in range(p.lamps):
        side = -1 if i % 2 else 1
        lamp(a, f"lamp{i}", (side * 5.0, (i // 2) * (length / (p.lamps / 2)) - length / 2 + 2, 0))
    return a
