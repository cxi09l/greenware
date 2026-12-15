"""A toy cart: a rounded body, a capsule axle, two wheels turned from a profile that turn on their hinges, and a
handle swept along an arch. Each kind has its own material, so every engine's volume can be read back."""
import math

from greenware import Asset, capsule, ellipsoid, hinge, revolve, sweep

PARAMS = {}
R_IN, R_OUT, WIDTH, SIDES = 0.06, 0.10, 0.04, 32  # each wheel: a ring turned with 32 sides
ARCH_R, ARCH_POINTS = 0.15, 33  # the handle: a 20 x 10 mm band over a half circle


def build(p):
    a = Asset("cart")
    body = a.part(ellipsoid(0.20, 0.12, 0.08, rings=12, segments=24), group="body", material="plaster",
                  at=(0, 0, 0.18))
    a.part(capsule(0.012, 0.30, axis="+y", sides=12, rings=3), group="axle", material="metal", at=(0, -0.15, 0.10))
    ring = [(R_IN, -WIDTH / 2), (R_OUT, -WIDTH / 2), (R_OUT, WIDTH / 2), (R_IN, WIDTH / 2), (R_IN, -WIDTH / 2)]
    for y in (0.13, -0.13):
        a.part(revolve(ring, axis="+y", sides=SIDES), group="wheel", material="rubber", on=body,
               at=(0, y, -0.08), moves=hinge("y", angle=(-90, 90)))
    arch = [(0.0, ARCH_R * math.cos(t), ARCH_R * math.sin(t))
            for t in (math.pi * i / (ARCH_POINTS - 1) for i in range(ARCH_POINTS))]
    a.part(sweep((0.02, 0.01), arch), group="handle", material="wood", on=body, at=(0, 0, 0.0))
    return a
