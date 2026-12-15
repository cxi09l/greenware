"""A reusable vault module for the pumping station."""
from masonry import vault as geometry


def build(p):
    return geometry().finish("vault")
