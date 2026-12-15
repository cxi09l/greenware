"""A tree beside the tarn. The wind blows toward +X. Author units are metres."""
from math import cos, sin, pi, radians

import numpy as np
from PIL import Image, ImageDraw

from greenware import Asset, declare, draw, drop, geom, mesh, ribbon, stem, streams

PARAMS = {
    "season": declare.choice("early", ["early", "late"], describe="Early green-gold or late copper-gold."),
    "seed": declare.seed(247, describe="Vary branch spacing, silhouette, needles, and bark."),
}

# The wind bends the leader twice. The roots and the tip stay anchored across seeds.
# Each row is z, x, y, trunk radius. The first three describe the buttress.
LEADER = np.array([
    [0.00,  0.00,  0.00, .242], [.12, -.02, .02, .205], [.41, -.09, .04, .150],
    [ .76, -.19,  .05, .129], [1.13, -.19, -.03, .117], [1.48, -.13, -.12, .112],
    [1.99,  .07, -.14, .100], [2.33, .16, -.05, .091], [2.77, .22, .07, .083],
    [3.12,  .18,  .12, .075], [3.49, .24, .16, .069], [3.83, .40, .16, .056],
    [4.13,  .56,  .09, .049], [4.40, .61, .00, .040], [4.69, .58, -.08, .032],
    [4.98,  .68, -.15, .021], [5.20, .83, -.15, .014], [5.40, .89, -.09, .005],
])


def woodgrain(rng):
    """Paint long staggered bark flakes, dark furrows and pale flecks of lichen."""
    y, x = np.indices((1024, 256), dtype=float)
    u = x + 2.2*np.sin(y*.038 + x*.074) + 2.9*np.sin(y*.069) + .7*np.sin(y*.43 + x*.27)
    v = y + 3*np.sin(x*.35) + 1.1*np.sin(x*.9 + y*.23)
    ridge = u / 11.64
    flute = np.floor(ridge).astype(int) % 22
    grain = v/35 + rng.random(22)[flute] + .38*(ridge % 1)
    variation = rng.uniform(.8, 1.15, (22, 32))[flute, np.floor(grain).astype(int) % 32]
    shade = variation + .11*np.cos(ridge*2*pi + .8)
    shade -= .48*np.exp(-14*(1 - np.cos(2*pi*ridge)))
    shade -= .29*np.exp(-20*(1 - np.cos(2*pi*grain)))
    shade += .2*np.exp(-40*(1 - np.cos(2*pi*(grain-.07))))
    shade += .046*np.cos(2*pi*ridge*4) + rng.normal(0, .041, x.shape)
    brown = shade[..., None] * [106, 74, 63]
    spots = np.sin(x*.71+np.sin(y*.14)) + np.sin(y*.19+x*.22) + np.cos(u*.146+v*.09)
    brown[spots > 2.45] *= [.94, 1.31, 1.30]
    return np.rint(brown).clip(0, 255).astype(np.uint8)


def needle_fan(rng, season):
    """Illustrate one flattened secondary twig with radiating tufts on short shoots."""
    width, height = 384, 640
    if season == "late":
        core, rim, bronze = [180, 108, 34], [255, 219, 83], [201, 86, 33]
    else:
        core, rim, bronze = [71, 125, 74], [222, 205, 81], [209, 125, 46]
    tint_base = tuple(int((a+b)/2) for a, b in zip(core, rim))
    image = Image.new("RGBA", (width, height), tint_base+(0,))
    brush = ImageDraw.Draw(image)

    def point(t):
        return np.array([192+9*sin(5*t)+7*sin(11*t), 4+548*t])

    def paint(p, q, color, thickness):
        d = q-p
        perp = np.array([-d[1], d[0]]) / max(.01, np.linalg.norm(d))
        offset = thickness*perp
        brush.polygon([tuple(p-offset*.68), tuple(p+offset*.7),
                       tuple(p+.51*d+offset*.44), tuple(q), tuple(p+.55*d-offset*.49)],
                      fill=tuple(np.rint(color).clip(0, 255).astype(int))+(255,))

    for start in np.linspace(.0, .90, 10):
        paint(point(start), point(start+.18), [122, 75, 42], 9-6*start)
    for i in range(14):
        t = .055 + .063*i
        side = 1 if i%2 == 0 else -1
        origin = point(t)
        spread = (.40+.63*sin(pi*(t**.78)))*rng.uniform(.86, 1.04)
        end = origin + np.array([side*108*spread, 63+31*t])
        paint(origin, end, [128, 100, 51], 6)
        for n in range(5):
            v = n/4
            foot = (1-v)*origin+v*end
            angle = side*(.22+v*.50)
            mix = min(1, .12*t+.68*v+rng.uniform(.0, .23))
            tint = (1-mix)*np.array(core) + mix*np.array(rim)
            if (i >= 10 and n >= 3) or (i%5 == 0 and n == 4):
                tint = np.array(bronze)
            for phi in np.linspace(-1.16, 1.16, 9):
                direction = angle+phi+rng.uniform(-.14, .14)
                tip = foot + rng.uniform(27, 62)*np.array([sin(direction), cos(direction)])
                paint(foot, tip, tint*rng.uniform(.73, 1.16), rng.uniform(4, 9))
    for phi in np.linspace(-.65, .65, 15):
        d = np.array([sin(phi), cos(phi)])
        paint(point(.97), point(.97)+rng.uniform(55, 100)*d, bronze, 8)

    # Align the twig base to the ribbon foot, including on builds with reversed V.
    sample = draw(ribbon(1.0, .4))
    foot = sample.uv0[sample.positions[:, 2] < .001]
    if foot[:, 1].mean() > .5:
        image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return image


def ring_body(rings, colors, row_uv, crease):
    """Closed trunk, roots and cones have the same strip and cap topology."""
    n = len(rings[0])
    points, uv, shades, faces = [], [], [], []
    for row, ring in enumerate(rings):
        for i in range(n+1):
            points.append(ring[i % n])
            uv.append((i/n, row_uv[row]))
            shades.append(colors[row][i % n])
        if row:
            for i in range(n):
                a = (row-1)*(n+1) + i
                b = a+n+1
                faces.extend(((a, a+1, b+1), (a, b+1, b)))
    # The fluted outline is concave. Only a central fan stays inside it.
    for row in (0, len(rings)-1):
        origin = len(points)
        points.append(np.mean(rings[row], axis=0))
        shades.append(np.mean(colors[row], axis=0))
        uv.append((.5, row_uv[row]))
        for i in range(n):
            a = row*(n+1)+i
            faces.append((origin, a, a+1) if row else (origin, a+1, a))
    return mesh(points, faces, uv0=uv, colors=shades, crease_deg=crease)


def bole(rng):
    rings, colors, v = [], [], []
    n = 20
    for z, x, y, radius in LEADER:
        ring, shade = [], []
        for i in range(n):
            a = 2*pi*i/n + .11*sin(z*1.8)
            r = radius * (1+.055*cos(i*pi)+.052*sin(i*6*pi/n+.8*z)+rng.uniform(-.021, .021))
            ring.append([x+r*cos(a), y+r*sin(a), z])
            # Cool wet foot, cinnamon light higher up.
            k = min(1, .56+z*.70)*(.91+.085*cos(i*pi+.2))
            shade.append([k, k, k*.97])
        rings.append(ring)
        colors.append(shade)
        v.append(z/5.4)
    return ring_body(rings, colors, v, 36)


def buttress(angle, length, kink, tall):
    # Arched ridges, an irregular toe, and a single point on the floor at each
    # of the last two stations. No flat underside coincides with the trunk cap.
    radial = np.array([cos(angle), sin(angle), 0])
    side = np.array([-sin(angle), cos(angle), 0])
    up = np.array([0., 0., 1.])
    rings, colors, v = [], [], []
    for t, w, h, base, curl in [
        (.09, .093, .362, .062, .0), (.34, .084, .214, .018, .2),
        (.58, .068, .107, .0, 1.), (.83, .043, .069, .0, .3), (1., .013, .023, .0, -.2),
    ]:
        origin = t*length*radial + kink*curl*side + base*up
        ring = [origin + w*x*side + tall*h*z*up
                for x, z in [(0, 0), (.99, .16), (.65, .64), (-.08, 1.), (-.85, .47), (-1., .15)]]
        rings.append(ring)
        colors.append([[.58, .61, .63], [.66, .69, .69], [.95, .98, .91],
                       [1., .99, .93], [.81, .85, .8], [.6, .62, .63]])
        v.append(.31+t*.23)
    return ring_body(rings, colors, v, 36)


def cone_shape():
    # Two spiralling ranks of light scale lips over a purple heart.
    rings, colors, v = [], [], []
    n = 7
    for k, (z, radius, hex_color) in enumerate([
        (0., .009, "#572B46"), (.018, .031, "#803865"), (.039, .033, "#BE6398"),
        (.044, .026, "#65305C"), (.064, .027, "#CD77AA"), (.080, .014, "#98406B"),
        (.088, .004, "#DF9D98"),
    ]):
        ring, shade = [], []
        for i in range(n):
            a = 2*pi*i/n+.19*k
            ring.append([radius*cos(a), radius*sin(a), z])
            shade.append(np.array(geom.srgb_hex(hex_color)[:3])*(.84+.15*cos(a*3)))
        rings.append(ring)
        colors.append(shade)
        v.append(z/.088)
    return ring_body(rings, colors, v, 28)


def edge_spray(length, width):
    # Preserve the leaf profile at the outer edges, where the strip sees only
    # a few tips. Wind still follows the parent bough.
    strip = draw(ribbon(length, width))
    return mesh(strip.positions, strip.indices, uv0=strip.uv0,
                normals=strip.normals, two_sided=True)


def axis_at(height):
    return (float(np.interp(height, LEADER[:, 0], LEADER[:, 1])),
            float(np.interp(height, LEADER[:, 0], LEADER[:, 2])), height)


def branch_base(skin, z, az):
    """Intersect the stem axis with the actual fluted bark at this height."""
    base = np.array(axis_at(z))
    ray = np.array([cos(radians(az)), sin(radians(az)), 0.])
    a, b, c = np.moveaxis(skin.positions[skin.indices], 1, 0)
    first, second = b-a, c-a
    cross = np.cross(ray, second)
    denom = np.sum(first*cross, axis=1)
    valid = abs(denom) > 1e-12
    divisor = np.where(valid, denom, 1.)
    offset = base-a
    perp = np.cross(offset, first)
    u = np.sum(offset*cross, axis=1)/divisor
    v = (perp @ ray)/divisor
    d = np.sum(second*perp, axis=1)/divisor
    hit = valid & (u >= -1e-8) & (v >= -1e-8) & (u+v <= 1.00000001) & (d > 0)
    # Sink the centre of the foot just under 1 mm for a seated join.
    radius = float(d[hit].min())-.0008
    return base+radius*ray, radius


def build(p):
    pick = streams(p.seed)
    a = Asset("tamarack")
    a.material("bark", base_color="#FFFFFF", base_map=woodgrain(pick("grain")), roughness=.94)
    a.material("needles", base_color="#FFFFFF", base_map=needle_fan(pick("needles"), p.season),
               roughness=.78, double_sided=True, alpha_mode="MASK", alpha_cutoff=.40)
    a.material("plum", base_color="#FFFFFF", roughness=.68)
    tree = bole(pick("bole"))
    skin = draw(tree)
    trunk = a.part(tree, group="leader", material="bark")
    rng = pick("roots")
    for i in range(7):
        angle = 2*pi*i/7 + rng.uniform(-.17, .17)
        root = buttress(angle, rng.uniform(.54, .92), rng.uniform(-.089, .096), rng.uniform(.82, 1.14))
        a.part(root, group="roots", material="bark", on=trunk)

    # Old storm breaks preserve a window beneath the lowest living tier.
    for z, az, length, pitch in [(1.26, -62, .29, 78), (1.39, 157, .42, 89), (1.93, 86, .39, 105)]:
        start, radius = branch_base(skin, z, az)
        a.part(stem(length-radius, (.036, .012), sides=5, bend=-12), on=trunk,
               group="snags", material="bark", at=start, turn=(-pitch, 0, az-90))

    # Each tier leans downwind. Branches on the windward edge stay short.
    # height, start azimuth, bough count, average reach, angle from vertical
    whorls = [
        (1.76, -38, 4, .91, 108), (2.08, 14, 5, 1.10, 108),
        (2.46, -16, 5, 1.17, 106), (2.91, 51, 4, 1.02, 103),
        (3.29, -57, 5, .94, 102), (3.72, 25, 5, .81, 96),
        (4.13, -36, 4, .64, 90), (4.49, 15, 5, .52, 81),
        (4.82, -19, 4, .38, 73), (5.09, 30, 3, .25, 59),
    ]
    cones = {(0, 0), (1, 4), (2, 2), (3, 0), (4, 1), (5, 3), (6, 0)}
    plum = cone_shape()
    for tier, (height, rotation, count, reach, angle) in enumerate(whorls):
        for i in range(count):
            rng = pick(f"branch_{tier}_{i}")
            z = height + rng.uniform(-.085, .085)
            az = rotation + 360*i/count + rng.uniform(-14, 14)
            wind = cos(radians(az))
            az -= 15*sin(radians(az))
            length = reach * (1+.21*wind) * rng.uniform(.88, 1.13)
            pitch = angle + rng.uniform(-8, 7)
            lift = rng.uniform(20, 37) if tier < 6 else rng.uniform(7, 17)
            over_water = (tier, i) == (0, 0)
            if over_water:
                # A low arm makes a shallow scoop above the tarn.
                az, length, pitch, lift = -24, 1.94, 115, 45
            start, radius = branch_base(skin, z, az)
            # A chain of tapering shoots holds the same arc at every distance.
            # Each section shares a wind anchor and a short overlap with its parent.
            spans = 4 if over_water else (3 if tier < 5 else 2)
            step = (length-radius)/spans
            chain = []
            for segment in range(spans):
                r0 = .008+.027*reach
                r = r0+(.004-r0)*segment/spans
                tip = r0+(.004-r0)*(segment+1)/spans
                if segment:
                    on, pos, rot = chain[-1], (0, 0, step-.0006), (lift/spans, 0, 0)
                else:
                    on, pos, rot = trunk, start, (-pitch+.5*lift/spans, 0, az-90)
                piece = a.part(stem(step, (r, tip), sides=4), on=on,
                               group="boughs", material="bark", at=pos, turn=rot,
                               key="waterside" if over_water and not segment else None)
                chain.append(piece)
            # Stagger the shoots along each bough. Avoid a coplanar fan by
            # rolling the pairs in opposite directions. One spray curls over its tip.
            shots = 10 if tier < 5 else (8 if tier < 8 else 5)
            if over_water:
                shots = 15
            for j in range(shots+1):
                side = -1 if j%2 else 1
                u = j/shots
                t = .20+.76*u+rng.uniform(-.026, .026)
                brush = (.23+.36*reach)*(1-.30*u)*rng.uniform(.83, 1.15)
                lean = side*(54-25*u)+rng.uniform(-9, 9)
                roll = side*rng.uniform(2, 42)
                up = rng.uniform(-14, 25)
                if j == shots:
                    lean, up, roll = 1, 5, -24
                elif j%4 == 2:
                    up, roll = 40, -side*32
                make_spray = edge_spray if tier in (0, 3, 9) else ribbon
                shape = make_spray(brush, brush*rng.uniform(.40, .58))
                # Hold the branch tips outside the cover strip at both distances.
                group = "outline" if j >= shots-1 or j == shots//2 else "sprays"
                if j == 0 and tier in (2, 5) and i%2 == 0:
                    group = "inner_shoots"
                lengthwise = t*spans
                index = int(lengthwise)
                a.part(shape, group=group, material="needles", on=chain[index], along=lengthwise-index,
                       turn=(up, lean, roll))
            if (tier, i) in cones:
                # Upright fruit is carried at the summit of a real moving shoot.
                index = int(.82*spans)
                shoot = a.part(stem(.172, (.008, .004), sides=4, bend=-12),
                               on=chain[index], along=.82*spans-index,
                               group="fruiting_twigs", material="bark", turn=(pitch-.82*lift-9, 0, 0))
                a.part(plum, on=shoot, along=.988, group="cones", material="plum")

    # Straight wisps keep the topmost strip stable when curved stems lose segments.
    top = a.part(stem(.28, (.014, .003), sides=4), on=trunk,
                 group="boughs", material="bark", at=branch_base(skin, 5.18, 24)[0], turn=(-42, 0, -66))
    for i in range(7):
        a.part(edge_spray(.27, .135), group="outline", material="needles",
               on=top, along=.17+.125*i, turn=(-40+i*6, 0, 137.5*i))

    a.behaviour("wind", reference_height=5.65)
    a.levels(3, inner_shoots=drop(1), cones=drop(2), fruiting_twigs=drop(2))
    a.targets(cover_by_band={1: .10, 2: .30}, triangles={0: 8499, 1: 6500, 2: 5000},
              closed=["leader", "roots", "snags", "boughs", "fruiting_twigs", "cones"])
    return a
