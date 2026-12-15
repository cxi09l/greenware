"""A reusable bulkhead module for the pumping station."""
from machinery import bulkhead as geometry


def build(p):
    return geometry().finish("bulkhead")
