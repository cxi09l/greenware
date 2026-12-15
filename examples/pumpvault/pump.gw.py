"""A reusable pump module for the pumping station."""
from machinery import pump as geometry


def build(p):
    return geometry().finish("pump")
