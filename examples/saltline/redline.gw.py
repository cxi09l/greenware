"""Redline, 1.92 m with boots and hair. Crimson or cobalt armour."""
from figure import figure
from wardrobe import COSTUME, DETAIL

PARAMS = {"colorway": COSTUME, "detail": DETAIL}


def build(p):
    return figure("redline", p.colorway, detail=p.detail)
