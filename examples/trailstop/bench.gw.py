"""A trail bench in metres. The origin is on the ground under the seat centre."""
from math import cos, radians, tan

from greenware import Asset, bevel, box, cylinder, declare, drop

PARAMS = {
    "width": declare.number(1.4, .95, 2.1, unit="m", describe="Full width of the seat, including both overhangs."),
    "paint": declare.color("#195954", describe="Paint on the frame and uprights."),
}


def build(p):
    bench = Asset("bench")
    bench.material("frame", base_color=p.paint, metallic=.35, roughness=.45)
    bench.material("cedar", base_color="#bb6330", roughness=.73)
    bench.material("honey", base_color="#dc9452", roughness=.69)
    bench.material("brass", base_color="#ebba63", metallic=.68, roughness=.31)

    def beam(group, size, at, finish="frame", tilt=0):
        return bench.part(bevel(box(*size), width=.004, segments=1), group=group, at=at,
                          material=finish, turn=(tilt, 0, 0))

    span = p.width - .32
    brace = beam("brace", (span, .048, .085), (0, 0, .31))
    tilt = -10
    lean = radians(-tilt)
    post_y, post_z = .29, .633
    post_depth, board_depth = .042, .037
    for x in (-span / 2, span / 2):
        beam("foot", (.095, .48, .041), (x, 0, .0205))
        beam("post", (.068, .11, .336), (x, 0, .204))
        beam("support", (.074, .49, .048), (x, 0, .38))
        beam("upright", (.058, post_depth, .55), (x, post_y, post_z), tilt=tilt)

    # Four boards with 10 mm gaps. The sitting points stay above the supports on resize.
    for i, y in enumerate((-.18, -.06, .06, .18)):
        beam("seat", (p.width, .11, .046), (0, y, .427), ("cedar", "honey")[i % 2])
        for sign in (-1, 1):
            bench.part(cylinder(.012, .004, sides=8), at=(sign * span / 2, y, .448),
                       group="fasteners", material="brass")
    for sign, name in ((-1, "left"), (1, "right")):
        bench.attach(name, on=brace, at=(sign * span / 2, 0, .14))

    # At a fixed height, a tilted board spans its depth divided by cos(lean).
    setback = (post_depth + board_depth) / (2 * cos(lean))
    for i in range(3):
        z = .64 + i * .113
        y = post_y + (z - post_z) * tan(lean) - setback
        beam("back", (p.width, board_depth, .102), (0, y, z),
             ("honey", "cedar", "honey")[i], tilt=tilt)
    beam("plaque", (.15, .014, .054), (0, .268, .866), "brass", tilt=tilt)

    bench.collider(box(p.width, .47, .45), name="base", at=(0, 0, .225))
    # The tilted top corner stays just below the top edge of the back.
    bench.collider(box(p.width, .076, .472), name="rest", at=(0, .275, .678), turn=(tilt, 0, 0))
    bench.levels(count=3, fasteners=drop(1), plaque=drop(2))
    bench.targets(triangles={0: 5000})
    return bench
