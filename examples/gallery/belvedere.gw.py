"""The great rose faces north above the seaward overlook."""
from twinports import end_wall, end_asset


def geometry():
    return end_wall(False)


def build(p):
    return end_asset(False)
