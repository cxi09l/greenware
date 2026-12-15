"""South end wall with a smaller oculus above the portico."""
from twinports import end_wall, end_asset


def geometry():
    return end_wall(True)


def build(p):
    return end_asset(True)
