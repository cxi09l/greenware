"""An exterior haunch and the pilaster on its opposite side."""
from atelier import Atelier, Y
from bays import crest


def geometry():
    s = Atelier()
    # Local -Y is the outside. Datum is the face of the exterior ashlar.
    for role, low, high, width, depth, cut in (
        ("limestone", 0., .381, 2.103, 1.884, .11), ("verde", .381, .91, 1.884, 1.686, .083),
        ("limestone", .91, 1.243, 1.938, 1.808, .115),
        ("limestone", 1.243, 5.88, 1.482, 1.546, .132), ("gilt", 5.88, 6.025, 1.582, 1.72, .107),
        ("carrara", 6.025, 6.287, 1.667, 1.893, .12), ("limestone", 6.287, 7.172, 1.52, 1.545, .13),
        ("limestone", 7.172, 12.549, .981, .881, .086), ("carrara", 12.549, 13.12, 1.15, 1.131, .127),
    ):
        s.box(role, (0, -.5*depth+.171, (low+high)*.5), (width, depth, high-low),
              clip=cut, bevel=min((high-low)*.21, .039))
    crest(s, (0, -1.397, 4.63), .584)
    s.beam("limestone", (0, -1.018, 7.01), (0, -.419, 9.515), .87, .944, along=(1,0,0))
    s.beam("verde", (0, -1.471, 7.179), (0, -.761, 9.981), .153, 1.11, along=(1,0,0))
    s.box("limestone", (0, -.516, 10.041), (1.13, 1.065, .248), bevel=.033)
    inside = s.local((0, .878, 0), yaw=180)
    inside.box("carrara", (0, -.176, 6.23), (.816, .482, 12.46), bevel=.062)
    for z, height, width, depth, role in (
        (1.896, .78, 1.121, .624, "verde"), (2.368, .164, 1.184, .704, "gilt"),
        (6.664, .224, .952, .604, "gilt"), (7.127, .308, 1.134, .696, "carrara"),
        (11.88, .318, 1.01, .553, "bronze"), (12.335, .579, 1.24, .702, "limestone"),
    ):
        inside.box(role, (0, -.5*depth, z), (width, depth, height), bevel=.027)
    s.join_plane(2, 0., direction=-1)
    s.contact(strength=.46)
    return s


def build(p):
    return geometry().finish("buttress", [("pier", (0, -.07, 4.), (1.912, 3.28, 8.))])
