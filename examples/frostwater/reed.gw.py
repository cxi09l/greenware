"""A stand of Typha and sedges at the first frost. All distances are metres."""

from math import atan2, cos, degrees, hypot, sin, tau

import numpy as np
from greenware import Asset, declare, drop, geom, mesh, ribbon, stem, streams


PARAMS = {
    "dragonfly": declare.toggle(True, describe="Perch a scarlet dragonfly on the right-hand cattail."),
    "seed": declare.seed(2741, describe="Vary leaf fans, spire lean, straw and frost."),
}

# The throat marks the base of the seed body. The sedges carry nodding ears.
#                root x,y     throat x,y,z    seed length, radius
CATTAILS = (
    (-.09,  .03,  -.242,  .06,  .924, .196, .024),
    (-.03, -.05,  -.109, -.19, 1.105, .207, .026),
    ( .04,  .03,   .072,  .21, 1.022, .185, .022),
    ( .08, -.03,   .245, -.08,  .840, .169, .023),
    ( .02, -.07,   .118, -.225, .941, .146, .019),
)
SEDGES = (
    (-.08, -.04,  -.304, -.152, .741, .146, .014),
    ( .07,  .07,   .223,  .248, .831, .161, .015),
    (-.02,  .08,  -.106,  .286, .777, .121, .012),
)


def paint(hex_code):
    return np.array(geom.srgb_hex(hex_code)[:3])


def unit(vec):
    return vec / np.linalg.norm(vec)


def fibres():
    """Light and dark fibres, with separate grain scales for velvet and veins."""
    rand = streams(7521)("grain")
    y, x = np.mgrid[0:512, 0:96]
    u = x / 95
    t = y / 511
    line = u + .002 * np.sin(t * 14 + u * 5) + .001 * np.sin(t * 49)
    veins = 222 + 5 * np.sin(line * 43 * tau) + 6 * np.cos(line * 13 * tau)
    veins += 22 * np.exp(-((u - .5) / .028) ** 2)
    veins += 19 * ((u < .026) | (u > .974))
    veins += rand.normal(0, 4, veins.shape) + rand.normal(0, 6, (1, 96))
    fleck = rand.random(veins.shape) < (.005 + .08 * t**5)
    veins += 24 * fleck
    fluff = 220 + rand.normal(0, 16, (256, 96))
    fluff += rand.normal(0, 11, (128, 48)).repeat(2, 0).repeat(2, 1)
    fluff += rand.normal(0, 9, (32, 12)).repeat(8, 0).repeat(8, 1)
    return {name: np.repeat(arr.clip(0, 255).astype("uint8")[:, :, None], 3, 2)
            for name, arr in (("velvet", fluff), ("veins", veins))}


def blade(rng, i, count):
    """Twist a folded blade as the upper third arches out under its own weight."""
    a = i * tau / count + rng.uniform(-.46, .46) * tau / count
    forward = np.array([cos(a), sin(a), 0.])
    across = np.array([-sin(a), cos(a), 0.])
    up = np.array([0., 0., 1.])
    root = forward * rng.uniform(.065, .147) + across * rng.uniform(-.055, .055)
    arch = rng.uniform(.2, 1.)
    reach = .135 + .286 * arch
    height = rng.uniform(.99, 1.25) - .47 * arch
    droop = .027 + .31 * arch**2
    width = rng.uniform(.032, .055)
    drift = rng.uniform(-.08, .08)
    twist = rng.uniform(-1.15, 1.15)
    face = rng.uniform(-.76, .76)
    winter = rng.random()
    if winter > .85:
        mid, high, tip = "#908040", "#DBAC5D", "#F4D798"
    elif winter > .63:
        mid, high, tip = "#4E7552", "#90B082", "#D3E6D4"
    elif winter > .34:
        mid, high, tip = "#74863B", "#C4C95C", "#E1DE99"
    else:
        mid, high, tip = "#637C31", "#94AE48", "#D3DD96"
    tone = np.array([paint(c) for c in ("#243F35", mid, high, tip)])
    tone *= rng.uniform(.78, 1.02)
    stations = np.linspace(0, 1, 6)
    vertices, colors, uv, triangles = [], [], [], []
    # One point at the tip avoids a zero-area final face.
    for j, t in enumerate(stations):
        # More samples where the tip folds over, fewer along the upright base.
        s = t * (1.44 - .44*t)
        r = (.22*s + .78*s*s) * (reach - root @ forward)
        z = height * (1.32*s - .32*s*s - droop*s**5)
        p = root + forward * r + across * drift * s**2 + up * z
        tangent = unit(forward * (.22 + 1.56*s) * (reach - root @ forward)
                       + across * 2*drift*s + up * height * (1.32 - .64*s - 5*droop*s**4))
        axis = unit(across - tangent * (tangent @ across))
        phi = face + twist * s*s
        wing = axis * cos(phi) + np.cross(tangent, axis) * sin(phi)
        keel = np.cross(tangent, wing)
        w = width * np.interp(s, (0, .20, .55, .84, .97, 1), (.53, .90, 1., .66, .22, 0.))
        col = np.array([np.interp(s, (0., .39, .80, 1.), row) for row in tone.T])
        start = len(vertices)
        coords = (0,) if s >= .9999 else (-1, 0, 1)
        for side in coords:
            q = p + side * wing * w * .5
            if not side:
                q += keel * w * (.205 - .122*s)
            if not j:
                q[2] = 0.
            vertices.append(q)
            shade = 1.19 if side == 0 else .86 if side < 0 else 1.
            colors.append(np.clip(col * shade, 0, 1))
            uv.append((.5 + side*.485, .01 + .98*s))
        if j:
            prev = start - 3
            for k in range(prev, start - 1):
                idx = start + k - prev if len(coords) > 1 else start
                triangles.append((k, k+1, idx))
                if len(coords) > 1:
                    triangles.append((k+1, idx+1, idx))
    return mesh(vertices, triangles, colors=colors, uv0=uv, two_sided=True)


def gradient(lo, hi, length):
    foot, tip = paint(lo), paint(hi)

    def shade(pos, normals):
        u = np.clip(pos[:, 2:3] / length, 0., 1.)
        return foot + u * (tip - foot)

    return shade


def culm(plant, group, on, at, turn, height, radii, lo, hi, sides=5, bend=0.):
    return plant.part(stem(height, radii, sides=sides, bend=bend),
                      on=on, at=at, turn=turn, group=group,
                      material="leaf", region="velvet", colors=gradient(lo, hi, height))


def wing_colour(span):
    # Amber leading edge, silvery membrane, dark stigma near the tip.
    ink = np.array([paint(c) for c in ("#FB8D34", "#FBDB8A", "#B0E5E6", "#735B55", "#E6FCF8")])

    def shade(pos, normals):
        u = pos[:, 2] / span
        return np.column_stack([np.interp(u, (0, .2, .6, .8, 1.), c) for c in ink.T])

    return shade


def dragonfly(plant, perch, height):
    """The spike and its rider share one wind branch. All roots touch a surface."""
    def segment(on, at, turn, length, radius, lo, hi, sides=4):
        return culm(plant, "dragonfly", on, at, turn, length, radius, lo, hi, sides)

    feet = segment(perch, (0, 0, height), 0, .008, (.00085, .0012), "#37252A", "#592620")
    chest = segment(feet, (0, 0, .008), (-67, 0, 23), .018, (.007, .0055), "#F44623", "#FF1710", 8)
    tail = segment(chest, (0, 0, .018), (4, 0, 0), .042, (.0043, .0026), "#FF6422", "#FF1720")
    segment(tail, (0, 0, .042), 0, .010, (.0028, .001), "#C92E24", "#3C1421")
    head = segment(chest, (0, 0, 0), (180, 0, 0), .009, (.0058, .003), "#EC3125", "#901A1B")
    for side in (-1, 1):
        segment(perch, (0, 0, height), (-57, 0, 23+29*side),
                .0086, (.00064, .0005), "#472E2D", "#39202A", 3)
        eye_x = .0058 - (.0058 - .003) / 3
        segment(head, (side*eye_x, 0, .003), (0, side*8, 0), .0055,
                (.0036, .0021), "#513339", "#132D2E")
        for back in (False, True):
            span = .059 if back else .064
            width = .017 if back else .012
            shoulder = .012 if back else .006
            # The two diagonal corners of the octagonal thorax.
            d = (.007 - .0015 * shoulder / .018) * .5**.5
            wing = ribbon(span, width, profile=(.29, .93, 1., .72, .48, .02), bend=6)
            plant.part(wing, group="dragonfly", material="leaf", region="veins",
                       on=chest, at=(side*d, -d, shoulder),
                       turn=(6, side*(66 if back else 103), 0), colors=wing_colour(span))


def flower(plant, rng, spec, pale):
    x, y, tx, ty, z, length, radius = spec
    jitter = rng.uniform(-.024, .024, 3)
    dx, dy = tx - x + jitter[0], ty - y + jitter[1]
    z += rng.uniform(-.024, .024)
    length *= rng.uniform(.94, 1.06)
    radius *= rng.uniform(.92, 1.06)
    # The arc through the root and throat is vertical at the root.
    d = hypot(dx, dy)
    angle = 2*atan2(d, z)
    arc = angle*z / sin(angle)
    shaft = culm(plant, "culms", None, (x,y,0), degrees(atan2(-dx,dy)), arc,
                 (.009,.005) if pale else (.012,.007), "#354F35", "#D7C06C", 4, -degrees(angle))
    if pale:
        ear = culm(plant, "awn", shaft, (0,d,z), (-degrees(angle)-12,0,0),
                   length*.98, (radius,.004), "#D49642", "#FFF5C8", 4, -67)
        return ear, length
    coat = culm(plant, "spadix", shaft, (0,d,z), (-degrees(angle),0,0),
                length*.91, (radius,.94*radius), "#8C351D", "#CE5929", 7)
    cap = culm(plant, "caps", coat, (0,0,length*.91), 0, length*.095,
               (.94*radius,.004), "#BA5732", "#E99450", 7)
    length_pin = .35*length
    pin = culm(plant, "pins", cap, (0,0,length*.095), 0, length_pin,
               (.003,.0008), "#E9B674", "#F6D298", 3)
    return pin, length_pin


def sward(plant, rng, i, count):
    a = i * tau / count + rng.uniform(-.46, .46) * tau / count + .13
    r = rng.uniform(.075,.138)
    base = (cos(a)*r, sin(a)*r, 0.)
    length = rng.uniform(.50,.605)
    width = rng.uniform(.035, .049)
    bend = rng.uniform(84.,119.)
    shade = rng.choice(("#A7B55D", "#CAD7AB", "#D4B463", "#ADC16D"))
    plant.part(ribbon(length, width, bend=-bend, profile=(.47, 1., .99, .93, .59, .01)),
               group="sward", at=base, turn=degrees(a)-90, material="leaf", region="veins",
               colors=gradient("#2A493A", shade, length*.63))


def build(p):
    plant = Asset("reed")
    plant.atlas("leaf", fibres(), roughness=.84, double_sided=True, gutter=8)
    pick = streams(p.seed)
    for pale, layout, name in ((False, CATTAILS, "spadix"), (True, SEDGES, "awn")):
        for i, spec in enumerate(layout):
            spike, length = flower(plant, pick(f"{name}_{i}"), spec, pale)
            if not pale and i == 3:
                perch = spike, length
    for i in range(34):
        plant.part(blade(pick(f"blades_{i}"), i, 34),
                   group="blades", material="leaf", region="veins")
    for i in range(18):
        sward(plant, pick(f"sward_{i}"), i, 18)
    rules = {}
    if p.dragonfly:
        dragonfly(plant, *perch)
        rules["dragonfly"] = drop(1)
    plant.behaviour("wind", reference_height=1.40)
    plant.levels(3, blades="keep", sward="thin", **rules)
    plant.targets(cover_by_band={1: .10, 2: .30}, triangles={0: 2199},
                  closed=["culms", "spadix", "awn", "pins", "caps"], max_gap_m=.0001)
    return plant
