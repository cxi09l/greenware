"""A reusable outlet module for the pumping station."""
from machinery import outlet as geometry


def build(p):
    return geometry().finish("outlet")
