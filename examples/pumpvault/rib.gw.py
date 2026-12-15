"""A reusable rib module for the pumping station."""
from masonry import rib as geometry


def build(p):
    return geometry().finish("rib")
