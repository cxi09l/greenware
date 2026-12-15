"""Pipit, a compact electric mail truck. Metres, Z up, forward along -Y."""
from math import cos, pi, sin

import numpy as np
from PIL import Image, ImageDraw
from greenware import Asset, bevel, box, cylinder, declare, draw, drop, geom, hinge, loft, mesh, revolve

PARAMS = {
    "enamel": declare.color("#E65426", describe="Paint on the cab, rails and fenders"),
    "fleet": declare.whole(27, 0, 999, describe="Three digits on both number plates"),
    "wheelbase": declare.number(1.96, 1.72, 2.22, step=.02, unit="m",
                                describe="Stretch the load bed behind the fixed cab"),
}

NOSE = -1.61
FRONT = -.98
TRACK = .645
RADIUS = .297
FLOOR = .749


def section(w, length, r, y=0):
    return [(x, v+y) for x, v in geom.profile_rounded_rect(w, length, r, corner_steps=5)]


def livery(a, p):
    """Two enamel badges share a small texture. Every letter is drawn on a 5 x 7 grid."""
    colours = {
        "paint": (p.enamel, .22, .34),
        "steel": ("#1E4045", .35, .46),
        "rubber": ("#242433", .0, .82),
        "glass": ("#295363", .43, .19),
        "cream": ("#FFEDC6", .16, .32),
        "trim": ("#A2B9B9", .61, .32),
        "signal": ("#FFAE2B", .15, .23),
        "lamp": ("#FFFFD4", .15, .26),
        "brake": ("#B32C26", .1, .25),
        "ash": ("#AF7544", 0., .66),
    }
    for key, (colour, metal, rough) in colours.items():
        a.material(key, base_color=colour, metallic=metal, roughness=rough)
    glyphs = {
        "P": (30, 17, 17, 30, 16, 16, 16), "I": (31, 4, 4, 4, 4, 4, 31),
        "T": (31, 4, 4, 4, 4, 4, 4), "-": (0, 0, 0, 31, 0, 0, 0),
        "0": (14, 17, 19, 21, 25, 17, 14), "1": (4, 12, 4, 4, 4, 4, 14),
        "2": (14, 17, 1, 2, 4, 8, 31), "3": (30, 1, 1, 14, 1, 1, 30),
        "4": (2, 6, 10, 18, 31, 2, 2), "5": (31, 16, 16, 30, 1, 1, 30),
        "6": (14, 16, 16, 30, 17, 17, 14), "7": (31, 1, 2, 4, 4, 8, 8),
        "8": (14, 17, 17, 14, 17, 17, 14), "9": (14, 17, 17, 15, 1, 1, 14),
    }

    def letters(ctx, text, x, y, cell, colour):
        for ch in text:
            for j, line in enumerate(glyphs[ch]):
                for i in range(5):
                    if line & (16 >> i):
                        u, v = x+i*cell, y+j*cell
                        ctx.rectangle((u, v, u+cell-1, v+cell-1), fill=colour)
            x += 6*cell

    ink, paper = "#143F48", "#FFF1CD"
    badge = Image.new("RGB", (384, 152), paper)
    d = ImageDraw.Draw(badge)
    d.rectangle((5, 5, 378, 146), outline=ink, width=4)
    d.ellipse((27, 27, 125, 125), fill="#EF6430")
    d.polygon([(15, 70), (67, 70), (119, 41), (89, 78), (120, 96), (68, 85)], fill=paper)
    d.polygon([(62, 71), (96, 62), (76, 81)], fill=ink)
    letters(d, "PIPIT", 148, 48, 7, ink)
    for j in (28, 113):
        d.rectangle((148, j, 350, j+6), fill="#EF6430")
    plate = Image.new("RGB", (240, 72), ink)
    d = ImageDraw.Draw(plate)
    d.rectangle((3, 3, 236, 68), outline=paper, width=2)
    letters(d, f"P-{p.fleet:03d}", 19, 12, 7, paper)
    a.atlas("lettering", {"post": np.array(badge), "number": np.array(plate)},
            gutter=5, metallic=.13, roughness=.39)


def sign(width, height):
    # The decorated face points along +X. Turn the whole part to put it on another face.
    shape = draw(box(.006, width, height))
    x, y, z = shape.positions.T
    _, ny, nz = shape.normals.T
    uv = np.column_stack((.5 + (y-ny*x)/(width+.009), .5 - (z-nz*x)/(height+.009)))
    return mesh(shape.positions, shape.indices, normals=shape.normals, uv0=uv)


def build(p):
    a = Asset("pipit")
    livery(a, p)
    rear = FRONT + p.wheelbase
    end = rear + .625
    groups = set()

    def add(name, mat, shape, at=(0, 0, 0), **kw):
        groups.add(name)
        return a.part(shape, group=name, material=mat, at=at, **kw)

    def panel(name, mat, dims, at, r=.01, **kw):
        return add(name, mat, bevel(box(*dims), r, segments=1) if r else box(*dims), at, **kw)

    def shell(name, mat, z, height, *bands):
        return add(name, mat, loft([section(*b) for b in bands], height, crease_deg=58),
                   (0, 0, z))

    mid = (end + NOSE)/2
    panel("chassis", "steel", (.743, end-NOSE, .185), (0, mid, .39), .023)
    a.collider(box(.743, end-NOSE, .185), name="chassis", at=(0, mid, .39))
    panel("battery", "steel", (1.18, p.wheelbase-.80, .24), (0, (FRONT+rear)/2, .345), .025)
    # Centre rails carry both the cab and bed. Keep them inside the steering sweep.
    panel("sill", "steel", (.72, end-NOSE-.07, .19), (0, mid, .56), .014)
    a.collider(box(.72, end-NOSE-.07, .17), at=(0, mid, .561), name="sill")
    # The cab is wide at the waist. The windshield leans back towards the roof.
    shell("nose", "paint", .646, .438, (1.46, 1.45, .17, -.887), (1.51, 1.47, .188, -.889))
    shell("belt", "cream", 1.068, .084, (1.519, 1.479, .188, -.889))
    shell("windows", "glass", 1.137, .591, (1.47, 1.407, .165, -.889), (1.338, 1.186, .16, -.787))
    roof = shell("roof", "cream", 1.713, .118, (1.42, 1.29, .17, -.805), (1.346, 1.22, .2, -.805))
    a.attach("roof_rack", on=roof, at=(0, -.805, .118))
    a.collider(box(1.423, 1.308, 1.134), at=(0, -.85, 1.222), name="nose")
    panel("chin", "paint", (1.446, .254, .31), (0, -1.474, .53), .052)
    panel("front_bumper", "steel", (1.586, .16, .131), (0, -1.61, .431), .031)
    for s in (-1, 1):
        panel("step", "steel", (.281, .403, .10), (.667*s, -.372, .4), .023)
        panel("skirt", "paint", (.391, .427, .259), (s*.561, -.375, .559), .016)
        panel("door", "paint", (.025, .668, .481), (s*.749, -.573, .885), .01)
        panel("door_grip", "steel", (.043, .17, .043), (s*.776, -.385, 1.), .008)
        for mat, r, y, depth in (("steel", .153, -1.585, .086),
                                 ("trim", .139, -1.66, .035), ("lamp", .114, -1.682, .024)):
            add("headlight", mat, cylinder(r, depth, axis="-y", sides=24), (.51*s, y, .861))
        add("door_badge", "lettering", sign(.438, .174), (s*.764, -.629, .872),
            turn=0 if s > 0 else 180, region="post")
        panel("signal", "signal", (.117, .048, .054), (s*.55, -1.611, .631), .015)
        panel("bump_stop", "rubber", (.116, .048, .165), (s*.475, -1.69, .431), .01)
        panel("post", "cream", (.064, .10, .643), (s*.65, -1.427, 1.432), .016,
              turn=(-19, -6*s, 0))
        panel("post", "cream", (.083, .135, .618), (s*.68, -.274, 1.429), .018,
              turn=(0, -6*s, 0))
        panel("divider", "cream", (.043, .042, .588), (s*.697, -1.084, 1.433), .009,
              turn=(-10, -6.4*s, 0))
        panel("wiper", "rubber", (.411, .027, .019),
              (s*.31, -1.566, 1.247), .005, turn=(-19, s*8, 0))
        panel("mirror_arm", "steel", (.27, .031, .038), (s*.808, -1.138, 1.253), .006)
        panel("mirror", "cream", (.112, .056, .204), (s*.918, -1.124, 1.326), .021)
    add("front_plate", "lettering", sign(.322, .095), (0, -1.692, .432), turn=-90, region="number")
    panel("visor", "cream", (1.277, .209, .032), (0, -1.417, 1.72), .01, turn=(7, 0, 0))
    for x in (-.45, 0, .45):
        panel("marker", "steel", (.121, .16, .053), (x, -1.30, 1.846), .013)
        panel("marker_lamp", "signal", (.092, .09, .041), (x, -1.35, 1.855), .015)
    panel("centre_post", "cream", (.037, .041, .636), (0, -1.487, 1.434), .007, turn=(-19.6, 0, 0))
    panel("grille", "steel", (.625, .039, .197), (0, -1.63, .852), .018)
    for i in (-1, 0, 1):
        panel("louvre", "cream", (.588, .022, .014), (0, -1.653, .854+i*.049), .004)
    # Stretch the load floor, its rails and the location of the tailgate together.
    start = -.105
    bed_y = (start+end)/2
    length = end-start
    deck = panel("tray", "paint", (1.515, length, .108), (0, bed_y, FLOOR-.054), .019)
    for i in range(-5, 6):
        panel("bed_slats", "ash", (.117, length-.094, .02),
              (i*.121, bed_y+.025, FLOOR+.009), .004)
    a.attach("cargo", on=deck, at=(0, .025, .073))
    a.collider(box(1.51, length, .127), at=(0, bed_y, FLOOR-.0445), name="tray")
    panel("bulkhead", "cream", (1.348, .062, .492), (0, start+.031, FLOOR+.246), .016)
    for s in (-1, 1):
        panel("rails", "paint", (.073, length-.045, .272), (s*.713, bed_y+.0225, FLOOR+.136), .012)
        panel("rail_top", "cream", (.078, length-.046, .039), (s*.713, bed_y+.025, FLOOR+.372), .009)
        for fraction in (.06, .5, .94):
            panel("upright", "paint", (.043, .048, .371),
                  (s*.754, start+fraction*length, FLOOR+.176), .008)
        for i in range(2):
            panel("stamping", "paint", (.018, length-.091, .023),
                  (s*.749, bed_y+.024, FLOOR+.09+i*.096), .007)
        panel("rear_skirt", "paint", (.49, .255, .21), (s*.517, end-.143, .562), .016)
        panel("tail_light", "brake", (.176, .063, .095), (s*.613, end, .562), .013)
    # The moving plate folds over two horizontal pins. Their supports stay outside
    # the tailgate's side edges, including through a quarter turn.
    for s in (-1, 1):
        axis = "+x" if s > 0 else "-x"
        panel("gate_foot", "steel", (.064, .117, .063), (s*.707, end+.005, FLOOR-.021), .006)
        add("gate_pin", "trim", cylinder(.024, .177, axis=axis, sides=16),
            (s*.555, end+.031, FLOOR))
    gate = add("gate", "paint", box(1.32, .06, .376, radius=.01, at=(0, 0, .188)),
               (0, end+.031, FLOOR), key="tailgate", moves=hinge("+x", (-90, 0)))
    add("back_plate", "lettering", sign(.4, .12), (0, .032, .168), on=gate, turn=90, region="number")
    panel("gate_rim", "cream", (1.298, .074, .042), (0, .002, .352), .009, on=gate)
    for s in (-1, 1):
        panel("latch", "steel", (.049, .045, .144), (s*.569, .046, .273), .009, on=gate)
        panel("chevron", "cream", (.228, .024, .037), (s*.385, .038, .171), .006, on=gate,
              turn=(0, -23*s, 0))
    a.attach("gate_tip", on=gate, at=(0, 0, .376))
    a.collider(box(1.32, .06, .376), on=gate, at=(0, 0, .188), name="gate")
    panel("rear_bumper", "steel", (1.58, .172, .118), (0, end-.023, .428), .018)
    # Fixed wheel centres, two kingpins and four separate rotating hubs.
    for axle, y in (("front", FRONT), ("rear", rear)):
        add("axle", "steel", cylinder(.05, 2*TRACK, axis="+x"), (-TRACK, y, RADIUS))
        for s, hand in ((-1, "left"), (1, "right")):
            tag = axle+"_"+hand
            # Extrude the raised arch along X. The inside is clear at full lock.
            points = []
            for radial, indices in ((.367, range(17)), (.327, range(16, -1, -1))):
                for i in indices:
                    angle = (.05 + .9*i/16)*pi
                    points.append((radial*cos(angle), radial*sin(angle)))
            add("fender", "paint", loft([points], .438, turn=(90, 0, 90), crease_deg=36),
                ((.393 if s > 0 else -.831), y, RADIUS))
            for j in (-1, 1):
                panel("stay", "steel", (.445, .065, .059),
                      (s*.57, y+j*.224, .580), .006)
            pivot = {"key": "steer_"+hand, "moves": hinge("+z", (-28, 28))} if axle == "front" else {}
            axis = "+x" if s > 0 else "-x"
            bearing = panel("spindle", "steel", (.09, .109, .109), (s*TRACK, y, RADIUS), .014, **pivot)
            a.collider(box(.217, .484, 2*RADIUS), name="wheel_"+tag, on=bearing)
            wheel = add("hub", "cream", cylinder(.175, .19, at=(-.095, 0, 0), axis="+x", sides=24),
                        on=bearing, key="roll_"+tag, moves=hinge("+x", (-180, 180)))
            profile = [(.165, -.082), (.26, -.117), (RADIUS, -.082), (RADIUS, .082),
                       (.26, .117), (.165, .082), (.165, -.082)]
            tyre = add("wheel_"+tag, "rubber", revolve(profile, axis=axis, sides=32), on=wheel)
            add("lip", "trim", revolve([(.143, .094), (.158, .094), (.156, .107),
                                          (.147, .11), (.143, .094)], axis=axis, sides=24), on=wheel)
            cap = add("cap", "paint", cylinder(.082, .036, axis=axis, sides=20),
                      (s*.094, 0, 0), on=wheel)
            for i in range(6):
                angle = i*pi/3
                add("wheel_stud", "steel", cylinder(.016, .022, axis=axis, sides=6),
                    (s*.094, .109*cos(angle), .109*sin(angle)), on=wheel)
            add("grease_cap", "cream", cylinder(.036, .014, axis=axis, sides=12),
                (s*.035, 0, 0), on=cap)
            panel("tyre_dab", "cream", (.013, .017, .043), (s*.104, 0, .207), .003, on=tyre)
            a.attach(tag, on=wheel, at=(s*.143, 0, 0))
    # Surface keys match the collider names. Publish the floor size to millimetres
    # so every engine reads the intended decimal dimensions.
    a.gameplay(surface={**{g: "rubber" for g in sorted(groups) if g.startswith("wheel_front_")
                           or g.startswith("wheel_rear_")}, "tray": "wood", "chassis": "metal",
                        "gate": "metal", "sill": "metal", "nose": "metal"},
               project={"mail": {"fleet": p.fleet, "wheelbase_m": p.wheelbase, "wheel_radius_m": RADIUS,
                                 "load_area_m": [1.327, round(length-.094, 3)]}})
    a.levels(3, tyre_dab=drop(1), wheel_stud=drop(1), grease_cap=drop(1), wiper=drop(1), stamping=drop(1),
             lip=drop(2), door_grip=drop(2), latch=drop(2), louvre=drop(2), chevron=drop(2),
             marker=drop(2), marker_lamp=drop(2))
    a.targets(triangles={0:12000, 1:7500, 2:6500}, closed=sorted(groups))
    return a
