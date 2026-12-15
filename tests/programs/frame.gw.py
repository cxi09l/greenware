"""The frame test: lopsided on every axis, so a mirror or a turn in any engine shows.

A base, a red nose toward the front (-Y), a green mark on +X (the asset's left), and a metal mast up
(+Z) standing off-centre toward the back-right.
"""
from greenware import Asset, box


def build(p):
    asset = Asset("frame")
    base = asset.part(box(0.40, 0.30, 0.10), group="base", material="stone", at=(0, 0, 0.05))
    asset.part(box(0.06, 0.12, 0.06), group="nose", material="roof", on=base, at=(0, -0.21, 0.0))
    asset.part(box(0.08, 0.04, 0.04), group="mark", material="leaf", on=base, at=(0.24, 0.05, 0.0))
    asset.part(box(0.03, 0.03, 0.30), group="mast", material="metal", on=base, at=(-0.14, 0.09, 0.20))
    return asset
