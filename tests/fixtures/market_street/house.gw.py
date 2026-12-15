"""The market street's house, from the review's kit."""
from greenware import Asset

from kit import house

PARAMS = {}


def build(p):
    a = Asset("house")
    house(a, "house", (0, 0, 0))
    return a
