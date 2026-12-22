"""Afterglow, 1.74 m with boots and hair. Pink bomber and harness."""
from figure import figure
from wardrobe import DETAIL

PARAMS = {"detail": DETAIL}


def build(p):
    return figure("afterglow", "crimson", detail=p.detail)
