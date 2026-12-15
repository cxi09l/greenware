"""A reusable crown module for the pumping station."""
from masonry import crown as geometry


def build(p):
    return geometry().finish("crown")
