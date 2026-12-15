"""Service positions and approach lights. Metres, +Z up, launch down −Y."""
import json
from math import cos, pi, sin

RIBS = (-760, -380, 0, 380, 760)
GATES = (
    (0, -4620, 175),
    (515, -9620, 592),
    (1715, -15345, 1022),
    (735, -20810, 793),
    (-1038, -26660, 1211),
    (-1535, -32790, 2240),
)
# The centres of the three outlying tracking stations and their turns about Z.
OUTPOSTS = (
    (3645, -7193, -1005, 18),
    (-5235, -15839, 2309, -24),
    (4155, -24805, 2952, 51),
)
SUN = (-.876, -.583, .391)
SHOTS = {
    "moored": ((-1177, -1679, 714), (-43, 12, 35), 50),
    "launch": ((0, 2256, 509), (0, -638, 58), 53),
    "observatory": ((-1456, -398, 444), (-618, 493, 28), 47),
    "under": ((906, -1350, -864), (-84, 0, -84), 52),
    "bridge": ((-341, 616, 153), (22, -647, 20), 57),
    "departure": ((-520, -2186, 410), (0, -4620, 175), 60),
    "pilot": ((289, -3442, 628), (-846, -4620, 155), 52),
    "relay": ((2848, -7981, -625), (3645, -7193, -1005), 50),
    "roadstead": ((-2197, -978, 1704), (-77, -124, -17), 45),
}


def markers():
    """Leading lights at the mouth, then paired marks either side of the route."""
    for x in (-654, 654):
        yield x, -1846, -226
    for a, b in zip(GATES, GATES[1:]):
        for side in (-1, 1):
            yield ((a[0]+b[0])*.5 + side*1450, (a[1]+b[1])*.5,
                   (a[2]+b[2])*.5 - 481)


def placements():
    yield 'spine', 'guideway', (0, 0, 0), 0
    yield 'port', 'meridian_station', (-765, 380, 0), 0
    for hand, name in ((-1, 'port'), (1, 'starboard')):
        yield 'viaduct', f'{name}_quay', (hand*417, 0, 0), 180 if hand < 0 else 0
    for i, y in enumerate(RIBS):
        yield 'saddle', f'cradle_{i+1}', (0, y, 0), 0
    for i, pos in enumerate(GATES):
        yield 'crossing', f'gate_{i+1}', pos, 0
    for i, pos in enumerate(markers()):
        yield 'pilot', f'mark_{i+1}', pos, 0
    for i, (x, y, z, yaw) in enumerate(OUTPOSTS):
        yield 'relay', f'relay_{i+1}', (x, y, z), yaw


def channel():
    """Gate clearances are circular, centred on each listed point in XZ."""
    return {
        "spawn": [0, 0, 0], "forward": [0, -1, 0], "up": [0, 0, 1],
        "sun": SUN, "frames": SHOTS, "far": 56000,
        "dock": {"halfWidth": 290, "floor": -260, "bow": -1090, "stern": 1090,
                 "freeAt": -2115},
        "gates": GATES, "clearRadius": 940, "markRadius": 570, "gateHalfDepth": 100,
        "markers": list(markers()), "markerRadius": 143,
        "relays": [p[:3] for p in OUTPOSTS], "relayRadius": 428,
        "signals": [(x, y, 55) for y in RIBS for x in (-301, 301)],
        "beacons": [[(x+963*cos(i*pi/2), y+59, z+963*sin(i*pi/2))
                     for i in range(4)] for x, y, z in GATES],
    }


if __name__ == "__main__":
    print(json.dumps(channel(), separators=(",", ":")))
