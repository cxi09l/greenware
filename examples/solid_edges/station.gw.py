"""A park visitor shelter with two open windows, an outward-opening door and an interior bench."""
from greenware import Asset, bevel, box, chamfer, cut, drop, fillet, hinge, loft

PARAMS = {"sill_radius": .016}


def build(p):
    asset = Asset("station")
    boxes = []

    def block(group, material, x0, x1, y0, y1, z0, z1, solid=False):
        shape = box(x1-x0, y1-y0, z1-z0, at=((x0+x1)/2, (y0+y1)/2, (z0+z1)/2))
        if group == "casing":
            shape = fillet(shape, p.sill_radius, edges="top") if z1-z0 < .08 else bevel(shape, .005, edges="sides")
        elif group == "floor":
            shape = chamfer(shape, .012, edges="top")
        asset.part(shape, group=group, material=material)
        if solid:
            boxes.append(group)

    block("floor", "stone", -3, 3, -2, 2, 0, .16, True)
    block("back", "plaster", -3, 3, 1.82, 2, .16, 2.86, True)
    block("west", "plaster", -3, -2.82, -1.82, 1.82, .16, 2.86, True)

    # The outer plaster faces have through cuts. Behind them, individual timber panels
    # fit around each opening and each supplies a solid rectangular collision shape.
    front = box(6, .025, 2.70, at=(0, -1.9875, 1.51))
    entry = box(1.20, .5, 2.42, at=(-1.0, -2, 1.06))
    window = box(1.80, .5, 1.05, at=(1.40, -2, 1.575))
    asset.part(cut(front, entry, window), group="front_cladding", material="plaster")
    for name, x0, x1, z0, z1 in (
        ("front_left", -3, -1.60, .16, 2.86), ("door_header", -1.60, -.40, 2.27, 2.86),
        ("front_middle", -.40, .50, .16, 2.86), ("front_right", 2.30, 3, .16, 2.86),
        ("front_sill", .50, 2.30, .16, 1.05), ("front_header", .50, 2.30, 2.10, 2.86),
    ):
        block(name, "wood", x0, x1, -1.975, -1.82, z0, z1, True)

    east = box(.025, 3.64, 2.70, at=(2.9875, 0, 1.51))
    side_window = box(.5, 1.88, 1.05, at=(3, .02, 1.575))
    asset.part(cut(east, side_window), group="east_cladding", material="plaster")
    for name, y0, y1, z0, z1 in (
        ("east_front", -1.82, -.92, .16, 2.86), ("east_rear", .96, 1.82, .16, 2.86),
        ("east_sill", -.92, .96, .16, 1.05), ("east_header", -.92, .96, 2.10, 2.86),
    ):
        block(name, "wood", 2.82, 2.975, y0, y1, z0, z1, True)

    # Set the uprights between the sill and header. Running them behind
    # the header would draw both front faces in the same plane.
    for x in (.465, 2.335):
        block("casing", "wood", x-.035, x+.035, -2.045, -2, 1.05, 2.10)
    block("casing", "wood", .43, 2.37, -2.045, -2, 2.10, 2.17)
    block("casing", "wood", .37, 2.43, -2.11, -2, .99, 1.05)
    for y in (-.955, .995):
        block("casing", "wood", 3, 3.045, y-.035, y+.035, 1.05, 2.10)
    block("casing", "wood", 3, 3.045, -.99, 1.03, 2.10, 2.17)
    block("casing", "wood", 3, 3.11, -1.05, 1.10, .99, 1.05)

    # The rebated timber frame lines the rough opening. Its outside faces carry the
    # leaf at the hinge, latch and head. Each jamb has a solid return into the wall.
    for name, x0, x1, inner0, inner1 in (
        ("hinge_jamb", -1.685, -1.575, -1.60, -1.575),
        ("latch_jamb", -.425, -.315, -.425, -.40),
    ):
        block(name, "wood", x0, x1, -2.035, -2.0, .16, 2.34, True)
        block(name + "_return", "wood", inner0, inner1, -2.0, -1.82, .16, 2.27, True)
    block("head_jamb", "wood", -1.575, -.425, -2.035, -2.0, 2.24, 2.34, True)
    block("head_return", "wood", -1.575, -.425, -2.0, -1.82, 2.24, 2.27, True)

    door = asset.part(box(1.18, .04, 2.09, at=(.59, -.02, 1.045)),
                      group="door", material="wood", at=(-1.59, -2.035, .17),
                      moves=hinge("z", angle=(-90, 0)))
    for height in (.53, 1.54):
        asset.part(box(.91, .018, .79), group="door_panel", material="wood", on=door, at=(.59, -.049, height))
    asset.part(fillet(box(.15, .075, .032), .008), group="handle", material="metal", on=door, at=(1.04, -.0775, 1.03))

    # The pentagonal roof encloses the attic and overhangs all four walls.
    gable = [(-3.20, 0), (3.20, 0), (3.20, .12), (0, .69), (-3.20, .12)]
    asset.part(loft([gable], 4.50, axis="+y", at=(0, -2.25, 2.86)), group="roof", material="roof")
    block("inside", "wood", -.80, 1.55, .94, 1.42, .60, .67)
    block("inside", "wood", -.80, 1.55, 1.39, 1.46, .82, 1.08)
    for x in (-.64, 1.39):
        block("inside", "wood", x-.045, x+.045, .98, 1.38, .16, .60)
        block("inside", "wood", x-.045, x+.045, 1.39, 1.46, .16, .82)

    asset.levels(count=3, inside=drop(from_level=1), door_panel=drop(from_level=2))
    asset.collision(boxes, shape="box")
    asset.collision(["roof"], shape="hull")
    return asset
