"""Layout of an underground pumping station. Metres, Z up, nave runs south to north."""

BAYS = (-18, -12, -6, 0, 6, 12, 18)
ARCHES = (-21, -15, -9, -3, 3, 9, 15, 21)
CROSSINGS = (-12, 0, 12)
SIDES = (-1, 1)
SPILLWAYS = ((1, -18), (-1, -6), (1, 6), (-1, 18))
OVERFLOWS = ((-1, -18), (1, 18))
STAGE = .96
TIDE = -.85
SPRING = 3.96
RADIUS = 4.32
LANTERNS = tuple((side*3.614, y, 2.93) for side in SIDES for y in ARCHES[1:-1])


def structures():
    """A single asset source per repeated bay, bridge, fitting and engine."""
    for i, y in enumerate(ARCHES):
        yield "rib", f"rib_{i}", (0, y, 0), 0
    for i, y in enumerate(BAYS):
        light = y in CROSSINGS
        yield "crown" if light else "vault", f"roof_{i}", (0, y, 0), 0
        yield "causeway", f"floor_{i}", (0, y, 0), 0
        for d in SIDES:
            turn = 0 if d == 1 else 180
            wing = "east" if d == 1 else "west"
            yield "gallery", f"{wing}_walk_{i}", (0, y, 0), turn
            if light:
                yield "bridge", f"{wing}_span_{i}", (0, y, 0), turn
            else:
                yield "outlet" if (d, y) in SPILLWAYS else "pump", f"{wing}_plant_{i}", (0, y, 0), turn
                if (d, y) in OVERFLOWS:
                    yield "header", f"{wing}_weir_{i}", (0, y, 0), turn
    for i, (x, y, z) in enumerate(LANTERNS):
        yield "lantern", f"lamp_{i}", (x, y, z), 0 if x > 0 else 180
    for d in SIDES:
        yield "bulkhead", "north" if d > 0 else "south", (0, 21*d, 0), 0 if d > 0 else 180
