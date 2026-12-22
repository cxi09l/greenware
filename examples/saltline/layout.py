"""Where everything in Saltline stands. Metres, +Z up.

The high street starts on a level terrace and runs downhill toward +Y to the
harbour. Shops line both sides, the road keeps to the east, and the street axis
swings four metres west and back on the way down. For a Y-up engine a point
(x, y, z) here is (x, z, -y).
"""
from math import atan, cos, degrees, radians, sin

import numpy as np

CURB, FAR_CURB = 1.265, 9.72        # road edges, east of the street axis
ROAD_DROP = .145                    # road surface below the pavements
CREST, GRADE = 1.14, .196           # where the slope starts, and its fall per metre
QUAY, SEA = -41.15, -43.36          # quay deck and still water
END = 211.                          # the street meets the quay
WEST_FRONT, EAST_FRONT = -4.09, 13.1
ROAD_START = -11.6                  # the street ends here against a paved forecourt


def ease(t):
    t = min(1., max(0., t))
    return t*t*(3-2*t)


def fall(y):
    """Pavement height along the street."""
    return max(QUAY, min(0., GRADE*(CREST-y)))


# The street axis eases through these points: (distance down the street, offset east).
BENDS = ((.7, 0.), (24., -3.98), (86., 0.))


def swing(y):
    """East offset of the street axis."""
    if y <= BENDS[0][0] or y >= BENDS[-1][0]:
        return 0.
    for (y0, x0), (y1, x1) in zip(BENDS, BENDS[1:]):
        if y <= y1:
            return x0+(x1-x0)*ease((y-y0)/(y1-y0))


def heading(y):
    """Degrees about +Z that turn +Y along the street axis."""
    return -degrees(atan((swing(y+.3)-swing(y-.3))/.6))


def ground(x, y):
    u = x-swing(y)
    return fall(y)-(ROAD_DROP if CURB < u < FAR_CURB and ROAD_START < y < END else 0.)


PITCH = degrees(atan(GRADE))


def turned(origin, turn, local):
    """A point given in a placed asset's own frame."""
    c, s = cos(radians(turn)), sin(radians(turn))
    return (origin[0]+local[0]*c-local[1]*s, origin[1]+local[0]*s+local[1]*c, origin[2]+local[2])


# ---------------------------------------------------------------- the corner at the top of the street

CAFE, CAFE_TURN = (-4.61, 1.51, .012), 90
CAFE_WIDTH = 5.9
CAFE_BALCONY = (-1.29, 3.65)        # front of the first floor rail and its top, in the café's frame
UPPER_BALCONY = (-1.03, 3.46)       # the same for the house at the head of the stair
STOREY = 2.9
WALL, WALL_TURN = (-1.5, -.6, 0.), 90   # the café bed: street face on the line of the kerb
SOIL = .64                              # top of its soil
STAIR = (-1.17, 1.47, 0.)
STAIR_EXIT = (-3.11, 6.50, 1.582)   # top step, in world
UPPER, UPPER_TURN = (-5.61, 7.72, 1.77), 90


def rail_flowers(origin, turn, local, size, flowering=True, lush=1):
    return ("flowers", turned(origin, turn, local), turn,
            dict(size=size, flowering=flowering, lush=lush, mount="rail"))


def corner():
    yield "cafe", "cafe", CAFE, CAFE_TURN, {}
    for i, x in enumerate((-1.32, .42)):
        yield "cafe_table", f"table_{i}", turned(CAFE, CAFE_TURN, (x, -.93, .236)), 82 if i else 86, {}
    yield "barista", "barista_0", turned(CAFE, CAFE_TURN, (-.58, .73, .24)), CAFE_TURN+16, dict(woman=False)
    yield "barista", "barista_1", turned(CAFE, CAFE_TURN, (.27, .74, .24)), CAFE_TURN-9, dict(woman=True)
    yield "daffodils", "daffodils", turned(CAFE, CAFE_TURN, (1.54, -1.35, .236)), 0, {}
    for i, (x, size, flowering) in enumerate(((.44, .86, False), (1.82, .86, False), (2.29, .86, True))):
        name, at, turn, params = rail_flowers(CAFE, CAFE_TURN, (x, *CAFE_BALCONY), size, flowering)
        yield name, f"cafe_flowers_{i}", at, turn, params

    yield "planter_wall", "planter_wall", WALL, WALL_TURN, {}
    yield "flowers", "corner_bloom", (-1.52, -.6, 1.02), WALL_TURN, dict(size=1.08, flowering=True, lush=2, mount="bed")
    yield "flowers", "corner_vines", (-1.52, -1.13, .96), WALL_TURN, dict(size=.68, flowering=False, lush=2, mount="bed")
    yield "agave", "agave_0", (-1.93, -.17, SOIL), 25, dict(size=.52)
    yield "agave", "agave_1", (-2.02, -1.08, SOIL), 140, dict(size=.52)
    yield "street_pine", "street_pine", (-2.42, -.8, SOIL-.04), 0, {}

    yield "stair", "stair", STAIR, 0, {}
    top = STAIR_EXIT[2]
    yield "upper_house", "upper_house", UPPER, UPPER_TURN, {}
    for i, x in enumerate((-1.535, .775)):
        name, at, turn, params = rail_flowers(UPPER, UPPER_TURN, (x, *UPPER_BALCONY), .86)
        yield name, f"upper_flowers_{i}", at, turn, params
    yield "roof_shade", "upper_shade", turned(UPPER, UPPER_TURN, (0, 1.433, 2.69)), UPPER_TURN, dict(width=5.8)
    yield "agave", "agave_2", (-1.95, 6.88, top+.62), 70, dict(size=.52)
    yield "flowers", "landing_bloom", (-1.965, 7.71, top+.676), 90, \
        dict(size=.66, flowering=True, lush=1, mount="box")
    yield "pine", "landing_pine", (-3.5, 8.7, top+.17), 40, dict(height=1.7)


# ---------------------------------------------------------------- the terraces down the hill

# (width, floors, shop front, stone, roof) per house kind.
HOUSES = {
    "a": (5.3, 2, True, 0, "parapet"), "b": (5.75, 2, True, 1, "open"),
    "c": (5.3, 2, True, 0, "parapet"), "d": (5.75, 2, True, 3, "parapet"),
    "e": (6.6, 1, False, 0, "parapet"), "f": (7.8, 1, False, 1, "none"),
    "g": (6.6, 2, False, 2, "none"), "h": (7.8, 2, False, 3, "parapet"),
    "i": (6.6, 3, False, 4, "none"), "j": (7.8, 3, False, 0, "parapet"),
}
# The houses on each side from the top of the street down, one letter per house.
WEST_HOUSES = "adcbadghgfiefffjijjeejeefjgff"
EAST_HOUSES = "badcbabcbhghghihjeghiefgejhihhgfe"
STARTS = {-1: 10.75, 1: -7.}
# What some houses carry, by (side, index): F a flowering box on the balcony (g a green one),
# r a box on the roof rail, p a potted agave on the roof, s a sailcloth shade.
DRESSING = {(-1, 0): "Frp", (-1, 1): "F", (-1, 2): "gr", (-1, 3): "sFp", (-1, 4): "Fr", (-1, 5): "F",
            (1, 0): "Frp", (1, 1): "F", (1, 2): "gr", (1, 3): "Fp", (1, 4): "Fr", (1, 5): "F",
            (1, 6): "sgrp", (1, 7): "F", (1, 8): "Fr"}
# Houses with a pine on the pavement in front.
PINES_AT = ((-1, 4), (-1, 9), (-1, 13), (1, 5), (1, 8), (1, 9), (1, 13))


def rows():
    """(side, index, y of the middle, x of the front, z, kind)."""
    for side, kinds in ((-1, WEST_HOUSES), (1, EAST_HOUSES)):
        near = STARTS[side]
        for i, kind in enumerate(kinds):
            width = HOUSES[kind][0]
            y = near+width/2
            x = swing(y)+(WEST_FRONT if side < 0 else EAST_FRONT)
            yield side, i, y, x, fall(near)+.133, kind
            near += width


def terraces():
    for side, i, y, x, z, kind in rows():
        width, floors, shop, tint, roof = HOUSES[kind]
        turn = 90 if side < 0 else -90
        at = (x, y, z)
        name = f"{'west' if side < 0 else 'east'}_{i:02d}"
        yield "townhouse", name, at, turn, dict(width=width, floors=floors, shop=shop, tint=tint, roof=roof)
        top = STOREY*floors
        dressing = DRESSING.get((side, i), "")
        shaded = "s" in dressing
        if shaded:
            yield "roof_shade", f"{name}_shade", turned(at, turn, (0, 1.19, top+.02)), turn, dict(width=5.8)
        if "F" in dressing or "g" in dressing:
            prog, p, t, params = rail_flowers(at, turn, (width*.33, -1.02, STOREY+1.09), .86, "F" in dressing)
            yield prog, f"{name}_flowers", p, t, params
        railed = roof == "parapet" or shaded  # an open roof with no shade has nothing to hang from
        if "r" in dressing and railed:
            prog, p, t, params = rail_flowers(at, turn, (-width*.34, -.96, top+(.96 if shaded else 1.33)), .86)
            yield prog, f"{name}_roof_flowers", p, t, params
        if "p" in dressing and (railed or roof == "open"):
            back, deck = (.7, top+.07) if roof == "open" else (-.58, top+.645)
            yield "planter_box", f"{name}_pot", turned(at, turn, (1.38, back, deck)), turn, {}
            yield "agave", f"{name}_agave", turned(at, turn, (1.38, back, deck+.37)), i*40, dict(size=.52)


def pines():
    n = 0
    for side, i, y, x, z, kind in rows():
        if (side, i) not in PINES_AT:
            continue
        # The pine's origin is its bed's top, level with the pavement at the bed's uphill edge.
        shop = HOUSES[kind][2]
        off = (1.9 if shop else 2.15) if side < 0 else 2.75
        yield "pine", f"pine_{n:02d}", (x-side*off, y, fall(y-.55)+.047), (i*47) % 360, \
            dict(height=4., crown=.72) if shop else dict(height=4.8, crown=.72, full=False)
        n += 1
    yield "kerb_pine", "kerb_pine", (10.74, -4.47, 0.), 0, {}


# Houses that carry the town on past the top of the street: (side, south edge, north edge, kind).
SOUTH = (("w", -6.75, -1.45, "a"), ("w", -12.5, -6.75, "d"), ("e", -12.3, -7., "a"))
CLOSING, CLOSING_FRONT, CLOSING_X = "adadadad", -14.6, -18.


def closure():
    """The top of the street: more frontage on both sides and a terrace of houses facing down it."""
    def house(name, at, turn, kind):
        width, floors, shop, tint, roof = HOUSES[kind]
        # Level ground: no stoop.
        return "townhouse", name, at, turn, dict(width=width, floors=floors, shop=shop, tint=tint, roof=roof,
                                                 stoop=False)

    for i, (side, lo, hi, kind) in enumerate(SOUTH):
        x, turn = (WEST_FRONT, 90) if side == "w" else (EAST_FRONT, -90)
        yield house(f"south_{i}", (x, (lo+hi)/2, .133), turn, kind)
    x = CLOSING_X
    for i, kind in enumerate(CLOSING):
        width = HOUSES[kind][0]
        yield house(f"closing_{i}", (x+width/2, CLOSING_FRONT, .133), 180, kind)
        x += width


# ---------------------------------------------------------------- the street itself

# (distance down the street, lamp kind)
LAMPS = ((1.14, "near"), (7.85, "near"), (17.9, "tall"), (24.8, "tall"), (36, "tall"), (49, "tall"),
         (66, "tall"), (84, "far"), (104, "far"), (124, "far"), (144, "far"), (164, "far"), (185, "far"),
         (205, "far"))
# kind: (height, reach of the arm, brasswork)
LAMP_SHAPE = {"near": (3.3, .45, True), "tall": (4.3, .74, True),
              "far": (4.3, .74, False)}
CROSSINGS = (2.43, 30, 73, 118, 177, 208)


def lamp_spots():
    """(index, side, position, turn, kind, height, reach)."""
    for i, (y, kind) in enumerate(LAMPS):
        for side, x in ((1, swing(y)+(.7 if i == 2 else .64)), (-1, swing(y)+FAR_CURB+.3)):
            height, reach, _ = LAMP_SHAPE[kind]
            yield i, side, (x, y, fall(y)), 0 if side > 0 else 180, kind, height, reach


def lamps():
    for i, side, at, turn, kind, height, reach in lamp_spots():
        yield "lamp", f"lamp_{i:02d}_{'w' if side > 0 else 'e'}", at, turn, \
            dict(height=height, reach=reach, ornate=LAMP_SHAPE[kind][2])


# (distance, lane east of the axis, vehicle, parameters)
TRAFFIC = ((23.1, 3.38, "coupe", dict(paint="#4D96C4", size=1.)), (16.9, 8.92, "truck", {}),
           (38., 3.56, "truck", {}), (46., 6.88, "coupe", dict(paint="#4D96C4", size=1.)),
           (63., 3.25, "coupe", dict(paint="#EAC59E", size=.86)), (85., 7.68, "coupe", dict(paint="#A94C3C", size=.86)),
           (116., 3.30, "coupe", dict(paint="#EAC59E", size=.86)), (132., 8.15, "truck", {}))


def traffic():
    for i, (y, lane, kind, params) in enumerate(TRAFFIC):
        at = (swing(y)+lane, y, fall(y)-ROAD_DROP+.004)
        # Vehicles face up their own -Y, so this heads them downhill and follows the grade.
        yield kind, f"car_{i}", at, (PITCH, 0, 180+heading(y)), params


def people():
    """Shoppers in loose knots on both pavements, turned every which way."""
    rng = np.random.default_rng(88)
    spots = []
    # (distance, side, how many): a few groups near the top, then a steady trickle.
    for y, side, count in ((16, "w", 2), (20, "e", 1), (22, "w", 3), (27, "w", 1), (23, "e", 2), (32, "w", 3),
                           (30, "e", 2), (36, "e", 1)):
        for k in range(count):
            u = rng.uniform(-1.6, -.1) if side == "w" else rng.uniform(10.5, 11.1)
            spots.append((u, y+.9*k+rng.uniform(-.3, .3), rng.uniform(-180, 180)))
    for i in range(31):
        u = rng.uniform(10.5, 10.9) if i % 3 == 1 else rng.uniform(-1.8, 0.)
        spots.append((u, 39+i*3.75+rng.uniform(-.8, .8), rng.uniform(-180, 180)))
    for i, (u, y, turn) in enumerate(spots):
        x = float(u)+swing(float(y))
        yield "pedestrian", f"person_{i:02d}", (x, float(y), ground(x, float(y))-.012), round(float(turn), 1), \
            dict(kind=(i*3+i//5) % 4)


# ---------------------------------------------------------------- the harbour

CRANES, CRANE_Y, CRANE_TURN = (-41, -17, 4), 408., -15
# Plan rectangles (x0, y0, x1, y1) of the harbour masonry.
SHORE = (-309., 201., 309., 243.)
APRON = (-95.5, 241., -62.5, 401.)
PIER = (-98., 400.5, 20., 419.5)
FINGERS = (-51, -20, 11, 42)
FINGER_Y = 253.
BERTHS = (245., 252.32, 259.64)
BERTH_OFFSET = 8.73

# Open water: (program, x, y, turn, parameters)
FLEET = (("freighter", -15, 389, 1.3, {}),
         ("launch", 27, 454, -12, dict(hull="#2A5C8E", size=1.16)),
         ("sloop", 44, 548, 8, dict(hull="#40658F", size=1.3)),
         ("sloop", -29, 281, 11, dict(hull="#B8493B", size=1.3)),
         ("launch", 16, 341, 18, dict(hull="#E6D7B8", size=.85)),
         ("sloop", 64, 351, -25, dict(hull="#B8493B", size=1.3)),
         ("sloop", -99, 529, 6, dict(hull="#40658F", size=1.3)))


# Boats in the marina berths: a row per finger, from the quay outward.
MOORINGS = (
    (("sloop", "#40658F"), ("launch", "#E6D7B8"), ("launch", "#2A5C8E")),
    (("launch", "#E6D7B8"), ("launch", "#2A5C8E"), ("sloop", "#B8493B")),
    (("launch", "#2A5C8E"), ("sloop", "#40658F"), ("launch", "#2A5C8E")),
    (("sloop", "#B8493B"), ("launch", "#2A5C8E"), ("launch", "#E6D7B8")))
ORANGE, BLUE, GREY = "#DF834B", "#426295", "#BCC7CD"
# The stacks on the cargo pier: rows of six from the seaward side, each cell listing its boxes bottom up.
STACKS = (
    ((ORANGE,), (BLUE, GREY, ORANGE), (GREY, BLUE), (ORANGE,), (GREY,), (BLUE, ORANGE, GREY)),
    ((GREY, ORANGE), (BLUE,), (ORANGE, BLUE, BLUE), (GREY, ORANGE), (BLUE,), (ORANGE, GREY)),
    ((BLUE, BLUE, GREY), (ORANGE, ORANGE), (GREY,), (BLUE, GREY, ORANGE), (ORANGE, BLUE), (GREY,)),
    ((ORANGE, GREY), (GREY,), (BLUE, ORANGE, ORANGE), (BLUE, GREY), (ORANGE,), (BLUE, ORANGE)))
SHEDS_Y = (244, 268, 292, 316, 340, 364, 388)
# Loose boxes on the apron: (y, paint).
APRON_BOXES = ((250, ORANGE), (268, BLUE), (286, ORANGE), (304, ORANGE), (322, BLUE), (346, BLUE), (364, ORANGE),
               (376, BLUE))
# Waterfront blocks at the foot of the street: (x, floors, tint). A gap is left where the street arrives.
BLOCKS = ((-73, 3, 1), (-65.9, 3, 1), (-58.9, 3, 1), (-51.8, 2, 0), (-44.7, 2, 0), (-37.7, 3, 1), (-30.6, 3, 1),
          (-23.5, 3, 1), (-16.4, 2, 0), (-9.4, 3, 1), (12, 2, 0), (19, 2, 0), (26, 2, 0), (33, 2, 0),
          (40.2, 3, 1), (47.2, 2, 0), (54.3, 3, 1), (61.4, 2, 0), (68.4, 2, 0))


def boats():
    for i, (kind, x, y, turn, params) in enumerate(FLEET):
        yield kind, f"vessel_{i:02d}", (x, y, SEA), turn, params
    n = len(FLEET)
    for x, row in zip(FINGERS, MOORINGS):
        for y, (kind, hull) in zip(BERTHS, row):
            yield kind, f"vessel_{n:02d}", (x+BERTH_OFFSET, y, SEA), .5, dict(hull=hull, size=.85)
            n += 1


def harbour():
    yield "quay", "quay", (0, 0, 0), 0, {}
    yield "bridge", "bridge", (20, 1080, -16.3), -2.5, {}
    yield "skyline", "skyline", (0, 2520, SEA), 0, {}
    for i, x in enumerate(CRANES):
        yield "crane", f"crane_{i}", (x, CRANE_Y, QUAY), CRANE_TURN, {}
    for row, cells in enumerate(STACKS):
        for col, stack in enumerate(cells):
            for level, paint in enumerate(stack):
                yield "container", f"container_{row}{col}_{level}", \
                    (-91+6.2*col, 409-2.7*row, QUAY+2.48*level+.04), 0, dict(paint=paint)
    for i, y in enumerate(SHEDS_Y):
        yield "warehouse", f"shed_{i}", (-85, y, QUAY), 0, {}
    for i, (y, paint) in enumerate(APRON_BOXES):
        yield "container", f"apron_{i}", (-68, y, QUAY+.14), 90, dict(paint=paint)
    for i, (x, floors, tint) in enumerate(BLOCKS):
        yield "harbor_block", f"block_{i:02d}", (x, 222, QUAY), 0, dict(floors=floors, tint=tint)
    for i, x in enumerate(FINGERS):
        yield "pontoon", f"pontoon_{i}", (x, FINGER_Y, SEA), 0, {}
    yield from boats()


def placements():
    """(program, key, at, turn, params) for the whole scene."""
    yield "street", "street", (0, 0, 0), 0, {}
    yield "wires", "wires", (0, 0, 0), 0, {}
    yield from corner()
    yield from terraces()
    yield from closure()
    yield from pines()
    yield from lamps()
    yield from traffic()
    yield from people()
    yield from harbour()
