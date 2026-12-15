"""Scene placement, site navigation and camera survey use one coordinate frame."""
from tides import CENTERS, AXES

TOWERS = (13.81, 24.873)
TREADS = (-20.46, -14., -7., 0., 7., 14., 20.46)
PORCH = (-7.806, -4.572, 4.572, 7.806)


def furniture():
    for side, end in ((-1, "south"), (1, "north")):
        for hand, bank in ((-1, "west"), (1, "east")):
            key = end + "_" + bank
            yield "landing", key+"_bench", (hand*13.55, side*36.654, -2.4), -90*hand
            yield "landing", key+"_settle", (hand*20.807, side*11.70, -2.4), 90*hand
            yield "mooring", key+"_bollard", (hand*18.381, side*39.431, -2.4), -45*hand*side


def structures():
    yield from furniture()
    for model in ("basin", "dais", "canvases", "vault", "portico"):
        yield model, model, (0, 0, 0), 0
    for i, y in enumerate((-20.514, *AXES[1:-1], 20.514)):
        yield "rib", f"meridian_{i}", (0, y, 0), 0
    for i, x in enumerate(PORCH):
        yield "order", f"propylaeum_{i}", (x, -26.531, -.55), 0
    for side, long, short in ((-1, "west", "south"), (1, "east", "north")):
        end = "entrance" if side < 0 else "belvedere"
        yield end, end, (0, side*21.48, 0), 0 if side < 0 else 180
        for hand, suffix in ((-1, "west"), (1, "east")):
            yield "pavilion", f"{short}_{suffix}", (hand*TOWERS[0], side*TOWERS[1], 0), 0 if side<0 else 180
        for i, y in enumerate(CENTERS):
            yield "arcade", f"{long}_arch_{i}", (9*side, y, 0), -90*side
        for i, y in enumerate(TREADS):
            yield "order", f"{long}_order_{i}", (9*side, y, 0), 0
        for i, y in enumerate(AXES):
            yield "buttress", f"{long}_pier_{i}", (14.88*side, y, 0), 90*side
        for i in range(12):
            yield "rail", f"{long}_sea_{i}", (side*24.089, 6*i-33, -2.4), 90
        for i in range(6):
            yield "rail", f"{short}_sea_{i}", (6*i-15, side*42.62, -2.4), 0
        for i in (-24, -18, -12, -6, 6, 12, 18, 24):
            yield "rail", f"{long}_walk_{i+24}", (side*19.212, i, 0), 90
