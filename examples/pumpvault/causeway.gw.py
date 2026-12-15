"""A reusable causeway module for the pumping station."""
from masonry import causeway as geometry


def build(p):
    return geometry().finish("causeway")
