# /// script
# dependencies = ["numpy"]
# ///
"""A long park pavilion with a curved canopy rib, repeated slats and three levels."""
import numpy as np

from greenware import Asset, box, cylinder, drop, sweep


def build(_params):
    pavilion = Asset("pavilion")
    pavilion.part(box(16, 5, 0.24), group="base", material="stone", at=(0, 0, -0.12))
    for x in np.linspace(-7.5, 7.5, 21):
        for y in (-2, 2):
            pavilion.part(cylinder(0.085, 2.6), group="post", material="metal", at=(x, y, 0))
    for x in np.linspace(-7.7, 7.7, 121):
        pavilion.part(box(0.08, 4.6, 0.06), group="slat", material="wood", at=(x, 0, 2.7))
    for y in (-2, 2):
        stations = np.linspace(-8, 8, 201)
        rail = [(x, y + 0.12 * np.sin(x), 2.62 + 0.22 * np.cos(x / 3)) for x in stations]
        pavilion.part(sweep((0.16, 0.10), rail), group="rail", material="roof")
    for x in (-6, -2, 2, 6):
        pavilion.part(box(1.8, 0.42, 0.09), group="seat", material="wood", at=(x, 1.7, 0.47))
    pavilion.levels(count=3, slat=drop(from_level=2), seat=drop(from_level=1))
    return pavilion
