"""The market street's lamp, from the review's kit."""
from greenware import Asset

from kit import lamp

PARAMS = {}


def build(p):
    a = Asset("street_lamp")
    lamp(a, "lamp", (0, 0, 0))
    return a
