"""Milo, platform three. All pattern dimensions below are in millimetres.
X is the porter's left. He looks along -Y, waving with his left hand.
"""
import numpy as np
from greenware import Asset, declare, drop, geom, mesh, simplify

PARAMS = {
    "coat": declare.color("#166064", describe="Wool on the coat and peaked cap"),
    "scarf": declare.color("#DA392D", describe="Main colour of the knitted scarf"),
    "brass": declare.color("#F3B85B", describe="Piping, cap badge, belt and fasteners"),
    "boots": declare.color("#754034", describe="Leather on both boots"),
}

pi = np.pi
ex, ey, ez = np.eye(3)
a0 = np.array
DARK = "#142E37"
HAIR = "#482B28"
SKIN = "#F5AD80"
RUSSET = "#DB7455"
CREAM = "#FFF0CA"
LEATHER = "#512F28"


def unit(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def rgb(colour):
    if isinstance(colour, str):
        return a0(geom.srgb_hex(colour)[:3])
    return a0(colour)


def mix(a, b, amount):
    return (1 - amount) * rgb(a) + amount * rgb(b)


def rot(degrees, axis=ez):
    x, y, z = axis
    skew = a0([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    r = np.deg2rad(degrees)
    return np.eye(3) + np.sin(r)*skew + (1-np.cos(r))*(skew @ skew)


def polar(n, power=1):
    angle = np.arange(n) * 2*pi / n
    v = a0([np.cos(angle), np.sin(angle)]).T
    v = np.sign(v) * np.abs(v)**power
    return v[:, 0], v[:, 1]


def stack(pattern, n=20, power=1):
    """Each row is height, half-width, half-depth, centre y, centre x."""
    u, v = polar(n, power)
    return a0([np.column_stack((x+u*rx, y+v*ry, z+0*v)) for z, rx, ry, y, x in pattern])


def bend(points, width, depth=None, n=8, ref=ey, power=1, flat=False):
    """Sections follow a path. ref gives the normal to their broad faces."""
    points = a0(points, dtype=float)
    t = unit(np.gradient(points, axis=0))
    u = unit(np.cross(ref, t))
    v = np.cross(t, u)
    if flat:
        u = np.broadcast_to(u[len(u)//2], u.shape)
        v = np.broadcast_to(v[len(v)//2], v.shape)
    s, c = polar(n, power)
    width = a0(width).reshape((-1, 1))
    depth = width if depth is None else a0(depth).reshape((-1, 1))
    return (points[:, None, :] + (u*width)[:, None, :]*s[:, None]
            + (v*depth)[:, None, :]*c[:, None])


class Portrait:
    def __init__(self, p):
        self.p = p
        self.asset = Asset("porter")
        for name, rough, metal in [
            ("wool", .88, 0), ("satin", .56, 0), ("lacquer", .27, .05), ("brass", .37, .48)
        ]:
            self.asset.material(name, base_color="#FFFFFF", roughness=rough, metallic=metal)
        self.frame, self.bones = {}, {}
        self.rigid, self.smooth, self.rules = {}, set(), {}

    def bone(self, role, parent, start, end):
        base = self.frame.get(parent, np.eye(4))
        d = a0(end) - a0(start)
        at = tuple((a0(start)/1000 - base[:3, 3]) @ base[:3, :3])
        toward = geom.bone_toward(base, d)
        length = float(np.linalg.norm(d))/1000
        self.bones[role] = self.asset.bone(role, on=self.bones.get(parent), at=at, toward=toward,
                                           length=length, role=role)
        self.frame[role] = geom.bone_world_frame(base, at=at, toward=toward)

    def local(self, bone, points):
        f = self.frame[bone]
        return (a0(points)/1000 - f[:3, 3]) @ f[:3, :3]

    def part(self, label, bone, colour, rings, mat="wool", *, close=False, crease=74, key=None,
             detail=False, soft=False, loose=False, density=.46, curved_base=False):
        rings = a0(rings)
        m, n = rings.shape[:2]
        idx = np.arange(m*n).reshape((m, n))
        a = idx if close else idx[:-1]
        b = np.roll(idx, -1, axis=0) if close else idx[1:]
        c, d = np.roll(b, -1, axis=1), np.roll(a, -1, axis=1)
        tris = np.stack((a, d, c, a, c, b), axis=-1).reshape((-1, 3))
        xyz = rings.reshape((-1, 3))
        if not close:
            end = m*n
            u, v = idx[0], idx[-1]
            if curved_base:
                # A fan would cut through a bent flap. Stitch across its thickness.
                base = [[0, n-1, 1], [n//2-1, n//2+1, n//2]]
                for j in range(1, n//2-1):
                    base.extend([[j, n-j, n-j-1], [j, n-j-1, j+1]])
                xyz = np.vstack((xyz, rings[-1].mean(axis=0)))
                tris = np.vstack((tris, base, np.column_stack((v*0+end, v, np.roll(v, -1)))))
            else:
                xyz = np.vstack((xyz, rings[0].mean(axis=0), rings[-1].mean(axis=0)))
                tris = np.vstack((tris, np.column_stack((u*0+end, np.roll(u, -1), u)),
                                  np.column_stack((v*0+end+1, v, np.roll(v, -1)))))
        paint = colour(xyz) if callable(colour) else np.tile(rgb(colour), (len(xyz), 1))
        shape = mesh(self.local(bone, xyz), tris, crease_deg=crease, colors=np.clip(paint, 0, 1),
                     orient="outward")
        part = self.asset.part(shape, group=label, material=mat, on=self.bones[bone], key=key)
        if soft:
            self.smooth.add(label)
        elif not loose:
            assert self.rigid.setdefault(label, bone) == bone
        self.rules[label] = drop(1) if detail else simplify(density, error=.055)
        return part

    def blob(self, label, bone, colour, centre, radii, mat="satin", *, axis=None, n=12, m=7, **opts):
        angles = np.linspace(-1.445, 1.445, m)
        u, v = polar(n)
        shape = a0([np.column_stack((u*np.cos(z), v*np.cos(z), u*0+np.sin(z))) for z in angles])
        shape = shape*radii
        if axis is not None:
            shape = shape @ axis.T
        return self.part(label, bone, colour, shape+centre, mat, crease=121, **opts)

    def cord(self, label, bone, colour, path, r, mat="brass", *, n=6, ref=None,
             loop=False, depth=None, power=1, **opts):
        path = a0(path)
        t = unit(np.roll(path, -1, axis=0) - np.roll(path, 1, axis=0)) if loop else unit(np.gradient(path, axis=0))
        if ref is None:
            ref = np.eye(3)[np.argmin(np.max(np.abs(t), axis=0))]
        if loop:
            u = unit(np.cross(ref, t))
            v = np.cross(t, u)
            co, si = polar(n)
            rings = path[:, None, :]+r*(co[:, None]*u[:, None, :]+si[:, None]*v[:, None, :])
        else:
            rings = bend(path, r, depth, n, ref=ref, power=power)
        return self.part(label, bone, colour, rings, mat, close=loop, **opts)

    def finish(self):
        for name, bone in self.bones.items():
            rigid = sorted(label for label, mount in self.rigid.items() if name == mount)
            if rigid:
                self.asset.skin(rigid, rigid=bone)
        if self.smooth:
            self.asset.skin(sorted(self.smooth), smooth=True)
        self.asset.levels(count=2, **self.rules)
        return self.asset


def skeleton(g):
    g.bone("hips", None, (0, 8, 840), (0, 8, 945))
    g.bone("spine", "hips", (0, 8, 945), (0, 2, 1100))
    g.bone("chest", "spine", (0, 2, 1100), (0, -1, 1285))
    g.bone("neck", "chest", (0, -1, 1285), (0, -7, 1406))
    g.bone("head", "neck", (0, -7, 1406), (0, -7, 1630))
    for side, s in (("right", -1), ("left", 1)):
        hip, knee, ankle, toe = leg_points(s)
        shoulder, elbow, wrist, hand = arm_points(s)
        g.bone(side+"_upper_leg", "hips", hip, knee)
        g.bone(side+"_lower_leg", side+"_upper_leg", knee, ankle)
        g.bone(side+"_foot", side+"_lower_leg", ankle, toe)
        g.bone(side+"_shoulder", "chest", (s*42, 0, 1260), shoulder)
        g.bone(side+"_upper_arm", side+"_shoulder", shoulder, elbow)
        g.bone(side+"_lower_arm", side+"_upper_arm", elbow, wrist)
        g.bone(side+"_hand", side+"_lower_arm", wrist, hand)


def leg_points(s):
    x, y = (151, 45) if s>0 else (-126, -39)
    return a0([(s*92, 8, 840), (s*115, y*.75-36, 465), (x, y, 109), (x+s*32, y-158, 51)])


def arm_points(s):
    if s > 0:
        return a0([(200, -1, 1242), (421, -42, 1081), (481, -192, 1288), (514, -206, 1440)])
    return a0([(-200, -1, 1242), (-283, 8, 961), (-299, -125, 744), (-292, -171, 608)])



def trousers(g, side, s):
    hip, knee, ankle, toe = leg_points(s)
    leg = side+"_upper_leg"
    blue = "#303D53"
    rows = []
    for z, rx, ry, forward in [
        (190, 55, 58, 0), (210, 62, 65, 1), (234, 67, 69, 6), (245, 65, 68, 2),
        (257, 62, 64, 2), (265, 61, 66, 6), (288, 63, 70, 8), (334, 69, 78, 9),
        (389, 73, 79, 6), (425, 71, 77, 0), (452, 72, 80, -3), (473, 73, 81, -2),
        (510, 72, 80, 2), (540, 74, 88, 6), (612, 81, 97, 3), (690, 90, 108, 1),
        (750, 91, 103, 3), (791, 90, 98, 5), (837, 89, 100, 5), (868, 76, 92, 2)
    ]:
        a, b = (ankle, knee) if z < 465 else (knee, hip)
        x, y, _ = a + (b-a) * ((z-a[2]) / (b[2]-a[2]))
        rows.append((z, rx, ry, y+forward, x))
    fabric = stack(rows, n=20, power=.93)
    fabric[[3, 5, 10, 12], :, 2] += (s*polar(20)[0]*4.6)[None, :]
    fabric[:, 15, 1] -= 3
    def tone(xyz):
        z = xyz[:, 2:3]
        return rgb(blue) * np.interp(z, [190, 212, 260, 400, 465, 650, 775, 830],
                                      [.43, .7, .82, 1, 1.05, 1, .62, .39])
    g.part(side+"_trouser", leg, tone, fabric, soft=True)
    g.cord(side+"_braid", leg, "#455668", fabric[1:-1, 0 if s>0 else 10], 3.8, "wool",
           loose=True, detail=True)
    # Rolled cuff, cut a little wider than the folds tucked into it.
    cuff = stack([(184, 63, 68, 0, 0), (189, 70, 74, 0, 0), (217, 71, 76, 0, 0),
                  (221, 66, 70, 0, 0)], n=18, power=.87)
    cuff += [rows[1][4], rows[1][3], 0]
    g.part(side+"_turnup", side+"_lower_leg", "#3D5066", cuff, crease=60)


def boot(g, side, s):
    ankle = leg_points(s)[2].copy()
    ankle[2] = 0
    toe_out = rot(13*s)
    bone = side+"_foot"
    label, trim = side+"_boot", side+"_laces"
    def at(xyz):
        return ankle + a0(xyz) @ toe_out.T
    def leather(xyz):
        x, y, z = ((xyz-ankle) @ toe_out).T
        lighter = np.clip((-y-60)/160, 0, 1) + np.clip((z-145)/75, 0, 1)
        return rgb(g.p.boots)*(.82+.4*lighter[:, None])
    # A deep stacked sole with a raised welt and a dark tread.
    sole = [(0, 70, 132, -61, 0), (5, 77, 140, -61, 0),
            (28, 81, 144, -61, 0), (33, 79, 142, -61, 0)]
    def shoe(rows, n=20):
        rings = stack(rows, n=n, power=.72)
        rings[:, :, 0] *= 1 + .082*np.clip((-rings[:, :, 1]-61)/91, -1, 1)
        rings[:, :, 2] += np.maximum(-rings[:, :, 1]-155, 0)**2 / 190
        return at(rings)
    g.part(label, bone, "#251E26", shoe(sole), "satin", crease=47)
    g.part(label, bone, "#B9723B", shoe([(28, 79, 143, -61, 0), (32, 82, 145, -61, 0),
                                        (40, 82, 144, -61, 0), (44, 77, 141, -61, 0)]),
           "satin", crease=52)
    g.part(label, bone, leather, shoe([
        (37, 77, 139, -61, 0), (48, 79, 140, -61, 0), (67, 78, 138, -61, 0),
        (84, 76, 129, -58, 0), (94, 71, 117, -49, 0), (103, 68, 98, -32, 0),
        (119, 65, 82, -16, 0), (137, 63, 76, -9, 0), (147, 64, 75, -6, 0),
        (180, 65, 73, -3, 0), (201, 63, 70, -1, 0), (206, 60, 66, -1, 0)
    ]), "satin")
    g.part(label, bone, LEATHER, shoe([(161, 67, 77, -5, 0), (167, 71, 79, -5, 0),
                                      (183, 72, 80, -5, 0), (190, 67, 74, -5, 0)], n=18), "satin")
    cap = a0([[-75, -121, 48], [-68, -120, 74], [-51, -119, 93], [-25, -119, 101],
              [0, -119, 102.5], [25, -119, 101], [51, -119, 93], [68, -120, 74], [75, -121, 48]])
    g.cord(trim, bone, LEATHER, at(cap), 3, "satin", ref=ey, detail=True)
    # Four brass hooks with brown laces.
    rows = [(109, -107), (127, -92), (146, -83), (163, -79)]
    for z, y in rows:
        for q in (-1, 1):
            g.blob(trim, bone, g.p.brass, at((q*34, y+4, z)), [7, 7, 6], "brass",
                   n=8, m=4, detail=True)
    for (z0, y0), (z1, y1) in zip(rows[:-1], rows[1:]):
        for q in (-1, 1):
            line = a0([[q*32, y0, z0+2], [0, (y0+y1)*.5-5+q*2, (z0+z1)*.5], [-q*32, y1+3, z1-1]])
            g.cord(trim, bone, "#C99153", at(line), 2.7, "wool", detail=True)



# The placket, collar, belt and pocket welts are cut on the same body as the coat.
CUT = [
    (770, 194, 132, 11, 0), (777, 201, 136, 11, 0), (784, 204, 139, 11, 0),
    (810, 207, 143, 10, 0), (858, 198, 139, 9, 0), (898, 186, 132, 8, 0),
    (934, 177, 127, 7, 0), (961, 174, 125, 6, 0), (991, 175, 126, 5, 0),
    (1036, 181, 129, 3, 0), (1105, 195, 136, 1, 0), (1158, 204, 137, 0, 0),
    (1201, 211, 133, 0, 0), (1231, 218, 127, 0, 0), (1254, 212, 116, 0, 0),
    (1274, 188, 102, 0, 0), (1291, 149, 86, 0, 0), (1306, 91, 65, 0, 0)
]
POWER = .86


def face_y(x, z, rows=CUT, rear=False):
    zz, a, b, c, _ = a0(rows).T
    rx, ry, y = (np.interp(z, zz, v) for v in (a, b, c))
    v = np.maximum(1-(np.abs(x)/rx)**(2/POWER), .001)**(POWER/2)
    return y + (1 if rear else -1)*ry*v


def coat(g):
    colour = g.p.coat
    gold = g.p.brass
    shadow = mix(colour, DARK, .61)
    light = mix(colour, "#679E97", .15)
    def value(xyz):
        x, y, z = xyz.T
        ao = np.interp(z, [763, 800, 920, 956, 984, 1025, 1150, 1250, 1295],
                       [.74, 1, .98, .56, .59, 1, 1.05, 1, .54])
        return rgb(colour)*ao[:, None]
    g.part("jacket", "spine", value, stack(CUT, n=32, power=POWER), loose=True)
    hem = stack([(765, 206, 143, 11, 0), (770, 210, 145, 11, 0), (782, 211, 146, 11, 0),
                 (788, 208, 143, 11, 0)], n=32, power=POWER)
    g.part("skirt", "hips", shadow, hem)
    g.cord("skirt", "hips", gold, hem[2], 3.6, loop=True, ref=ez)
    # The centre piped overlap meets the collar in a V.
    for part, bone, zs in [
        ("tail", "hips", [780, 810, 858, 898, 934, 950]),
        ("placket", "spine", [982, 1036, 1105, 1158, 1173])
    ]:
        x = 29
        path = [(x, face_y(x, z)-2, z) for z in zs]
        g.cord(part, bone, DARK, path, 7.5, "wool", depth=4.5, ref=ey, loose=True)
        edging = a0(path)+[2, -3.5, 0]
        edging[0, 2] += 4
        edging[-1, 2] -= 4
        g.cord(part, bone, gold, edging, 2.75, ref=ey, loose=True)
    for s in (-1, 1):
        # Pointed collar and inclined slash pockets.
        collar = [(1148, 0, 6), (1197, 39, 69), (1243, 64, 138), (1258, 73, 146),
                  (1275, 78, 121), (1292, 82, 93)]
        piece = []
        trim = []
        u, v = polar(14, power=.64)
        for z, inside, outside in collar:
            x = s*(inside+(outside-inside)*(u+1)*.5)
            y = face_y(x, z)-8+v*7
            piece.append(np.column_stack((x, y, z+0*x)))
            trim.append((s*outside, face_y(outside, z)-8, z))
        g.part("lapels", "chest", light, piece)
        g.cord("lapels", "chest", gold, trim, 3.3, ref=ey)
        xs = s*a0([66, 78, 96, 118, 136, 153, 162])
        zs = 844 + (np.abs(xs)-66)*.43
        welt = np.column_stack((xs, face_y(xs, zs)-5, zs))
        g.cord("pockets", "hips", shadow, welt, [6, 14, 15, 15, 15, 14, 6], "wool",
               depth=6, ref=ey, n=10, power=.63)
        g.cord("pockets", "hips", gold, welt+[0, -4, 10], 2.7, ref=ey)
        # Domed uniform buttons with a raised rim.
        for z in [1049, 1127, 1203]:
            x = s*(69+(z-1049)*.085)
            y = face_y(x, z)
            bone = "spine" if z<1100 else "chest"
            label = "brass_low" if z<1100 else "brass_high"
            g.blob(label, bone, DARK, (x, y, z), [17, 6, 17], "satin", n=10, m=5)
            g.blob(label, bone, gold, (x+s, y-6, z), [13.2, 7, 13.2], "brass", n=12, m=6)
            u, v = polar(10)
            rim = np.column_stack((x+s+9*u, y-11+u*s, z+9*v))
            g.cord(label+"_rim", bone, "#FAD985", rim, 1.2, loop=True, ref=ey, detail=True)
        # Side seam and back waist darts.
        for x1, x2 in ((98, 86),):
            path = [(s*x, face_y(x, z, rear=True)+1, z) for x, z in
                    [(x1, 784), (x1-8, 850), (x2, 925), (x2, 990), (91, 1040), (107, 1100), (123, 1160)]]
            g.cord("darts", "spine", shadow, path, 3.2, "wool", loose=True, detail=True)
    xs = np.linspace(-194, 194, 24)
    zs = 1145 + .0018*xs**2
    g.cord("yoke", "chest", light, np.column_stack((xs, face_y(xs, zs, rear=True)+1, zs)), 5, "wool")
    # Belt keeper and buckle in front of the placket.
    belt = stack([(932, 178, 131, 6, 0), (936, 185, 138, 6, 0), (985, 185, 138, 6, 0),
                  (990, 179, 131, 6, 0)], n=32, power=POWER)
    g.part("belt", "spine", LEATHER, belt, "satin", crease=52)
    for z in (943, 979):
        g.cord("welt", "spine", "#8C5341", belt[1]+[0, 0, z-936], 1.65,
               "satin", loop=True, ref=ez, detail=True)
    frame = a0(geom.profile_rounded_rect(81, 54, 9, corner_steps=3))
    g.cord("buckle", "spine", gold,
           np.column_stack((frame[:, 0], frame[:, 0]*0-137, frame[:, 1]+960)),
           6, n=8, loop=True, ref=ey)
    g.cord("buckle", "spine", gold, [(-40, -141, 961), (3, -141, 961)], 4)
    for s in [-1, 1]:
        g.blob("buckle", "spine", gold, (s*74, -126, 960), [6.5, 6.5, 6.5],
               "brass", n=8, m=5)


def scarf(g):
    red = g.p.scarf
    deep = mix(red, "#7F1429", .64)
    rose = mix(red, "#FFC06B", .14)
    # Three overlapping coils of the knit, rising toward one cheek.
    g.blob("throat", "neck", RUSSET, (0, 0, 1358), (82, 67, 98), n=18)
    for i, (z, x, y, band, tilt, shade) in enumerate([
        (1294, 124, 117, 37, -7, deep), (1321, 128, 117, 36, 10, red), (1347, 119, 109, 31, 3, red)
    ]):
        rows = [(v*band, x+k, y+k, -11, 0) for v, k in [(-1, -27), (-.72, -6), (-.22, 0),
                                                        (.35, 0), (.83, -9), (1, -22)]]
        knit = stack(rows, n=28, power=.92) @ rot(tilt, ey).T + [0, 0, z]
        g.part("scarf", "neck", shade, knit)
        if i==1:
            g.cord("scarf", "neck", rose, knit[3], 3.4, "wool", loop=True, ref=ez)
    g.blob("scarf", "neck", red, (-102, -102, 1295), [56, 46, 52], "wool", n=16, m=8, axis=rot(-24, ey))
    # Two tails, cut at different lengths, finished in paired woven stripes.
    for index, (x0, z0, offset, shade) in enumerate([(-160, 1152, 10, deep), (-124, 1080, 43, red)]):
        def tailrow(t, extra=0):
            x = x0 + (-113+12*index-x0)*t + 8*np.sin(2*pi*t)
            z = z0 + (1282+13*index-z0)*t
            y = face_y(x, min(1250, z))-offset-19-(1-t)*8
            y = y*(1-t**4) + (-139 - 7*index)*t**4
            u, v = polar(16, power=.67)
            w = 39-7*t
            return np.column_stack((x+(w+extra)*u, y+(12+extra)*v-4*u**2-4*u, z+7*u))
        levels = [0, .03, .1, .2, .32, .45, .58, .71, .8, .9, 1]
        g.part("muffler", "chest", shade, [tailrow(t) for t in levels], "wool")
        for t, thick, ink in [(.10, .045, CREAM), (.18, .025, "#F39B4B")]:
            g.part("stripes", "chest", ink, [tailrow(t, 2.9), tailrow(t+thick, 2.9)],
                   "wool", crease=40)
        for x in np.linspace(-31, 31, 7):
            y = face_y(x0, z0)-offset-27-4*(x/39)**2-4*x/39
            path = [(x0+x, y, z0+6+x*.18), (x0+x-2, y-2, z0-7+x*.18),
                    (x0+x-6, y-4, z0-19+x*.18+3*np.cos(x))]
            g.cord("fringe", "chest", shade, path, [4.7, 4.8, 2.7], "wool", detail=True)



def sleeve(g, side, s):
    shoulder, elbow, wrist, _ = arm_points(s)
    a, b = unit(elbow-shoulder), unit(wrist-elbow)
    upper = side+"_upper_arm"
    lower = side+"_lower_arm"
    # Round the sharp elbow into a bend whose inside radius clears the wool.
    path = geom.rounded_path(a0([shoulder, elbow, wrist], float), radius=91, steps=9)
    seam = np.vstack(([shoulder+a*t for t in (-49, -35, -11, 22, 67, 115)], path[1:-1],
                      [wrist-b*t for t in (128, 96, 83, 73, 63, 37, 19)]))
    radii = [28, 54, 76, 83, 78, 71] + list(np.linspace(66, 64, len(path)-2)) + [65, 63, 61, 63, 60, 55, 51]
    cloth = bend(seam, radii, a0(radii)*1.05, n=18)
    def dye(xyz):
        d = np.linalg.norm(xyz-wrist, axis=1)
        return rgb(g.p.coat)*np.interp(d, [0, 69, 80, 175, 470], [.7, .74, 1, .96, 1.08])[:, None]
    g.part(side+"_sleeve", upper, dye, cloth, soft=True)
    # Shirt, dark cuff and two gold stripes, both parallel to the cuff end.
    def cuff(pattern, shade, name="cuff", mat="wool"):
        q, r = a0(pattern).T
        pts = [wrist+b*t for t in q]
        g.part(side+"_"+name, lower, shade, bend(pts, r, n=16 if shade==CREAM else 18), mat, crease=57)
    cuff([(-63, 61), (-58, 64), (-20, 61), (-14, 58)], DARK)
    cuff([(-31, 48), (-14, 49), (-3, 48), (0, 43)], CREAM)
    cuff([(-57, 65), (-47, 64.5)], g.p.brass, "braid_cuff", "brass")
    cuff([(-40, 63.8), (-35, 63.6)], g.p.brass, "braid_cuff", "brass")
    # Braided shoulder board, with one polished snap fastener.
    board = a0([[s*104, 0, 1296], [s*133, 0, 1294], [s*175, 0, 1281],
                [s*210, -4, 1268], [s*238, -8, 1252]])
    if s>0:
        board[:, 2] += [0, 1, 12, 19, 30]
    g.cord(side+"_board", upper, DARK, board, [11, 28, 32, 34, 27], "wool", depth=9,
           n=12, power=.67, ref=ez)
    g.cord(side+"_board", upper, g.p.brass, board + [0, -24, 4], 4, ref=ey)
    g.blob(side+"_board", upper, g.p.brass, board[1]+[0, 0, 8], (12, 12, 7), "brass", n=10, m=5)


def hand(g, side, s):
    waving = s > 0
    _, _, wrist, knuckles = arm_points(s)
    bone = side+"_hand"
    forward = unit(knuckles-wrist)
    across = unit(np.cross(ey if waving else -ex, forward))
    back = np.cross(forward, across)
    orient = a0([across, back, forward])
    def at(xyz):
        return wrist + a0(xyz) @ orient
    def blush(xyz):
        t = ((xyz-wrist) @ forward)[:, None]
        return mix("#E6926D", SKIN, np.interp(t, [-10, 30, 80, 110, 140, 190], [.38, .9, .94, .66, .9, .4]))
    palm = stack([(-12, 31, 21, 2, 0), (1, 34, 24, 0, 0), (29, 44, 27, -2, 0),
                  (52, 50, 26, -1, 0), (72, 51, 23, 0, 0), (88, 47, 19, 0, -s*2),
                  (98, 38, 11, 1, -s*4)], n=16, power=.86)
    palm_part = g.part(side+"_palm", bone, blush, at(palm), "satin", key=side+"_palm_core")
    g.blob(side+"_thenar", bone, SKIN, at((-s*26, -15, 43)), (26, 17, 39), "satin",
           n=10, m=7, axis=orient.T @ rot(-s*24, ey))
    if waving:
        thumb = [(-26, -11, 28), (-45, -14, 48), (-63, -17, 59), (-82, -19, 78),
                 (-88, -19, 88), (-88.7, -19, 94), (-88.5, -19, 98)]
        r = [17, 20, 16, 14, 12.5, 9, 4]
    else:
        thumb = [(24, -12, 25), (37, -24, 44), (40, -39, 60), (37, -50, 76),
                 (30, -55, 87), (25, -54, 92), (22, -54, 95)]
        r = [17, 19, 17, 15, 14, 10, 5]
    g.cord(side+"_fingers", bone, blush, at(thumb), r, "satin", n=10,
           ref=back if waving else across)
    for i, (x, length, size) in enumerate([(-35, 89, 13), (-10, 101, 13), (14, 89, 12.3), (36, 67, 10.7)]):
        if waving:
            t = a0([0, .2, .46, .69, .83, .92, .98, 1])
            spread = [-16, -2, 11, 24][i]
            points = np.column_stack((x+t*spread, 1-9*t**2-5*t**4, 83+length*t))
            radii = size*a0([1.16, 1.04, 1, .91, .87, .78, .56, .24])
        else:
            curl = [(-1, 79), (2, 99), (-6, 119), (-21, 130), (-37, 132), (-49, 124),
                    (-54, 109), (-51, 97), (-48, 90), (-46, 87)]
            points = a0([(-x, y, z) for y, z in curl]) @ rot([4, 0, -3, -6][i], ex).T
            points[:, 2] += [-3, 1, -1, -7][i]
            radii = size*a0([1.15, 1.06, 1, .98, .93, .9, .85, .83, .65, .32])
        g.cord(side+"_fingers", bone, blush, at(points), radii, "satin", n=10,
               ref=back if waving else across)
    if waving:
        for line in [
            [(-41, -19, 64), (-27, -28, 61), (-13, -29, 48), (-8, -28, 26)],
            [(-24, -25, 68), (-5, -25, 67), (17, -24, 63), (33, -22, 56)]
        ]:
            g.cord("palm_lines", bone, "#DA8C68", at(line), 1.5, "satin", detail=True)
    else:
        # The grip is on the hand bone, at the centre of the curl, facing out.
        frame = g.frame[bone][:3, :3]
        g.grip = at([0, -27, 106]), across
        g.asset.attach("right_grip", on=palm_part, at=g.local(bone, g.grip[0]),
                       facing=-ey @ frame, up=ez @ frame)



HEAD = [
    (1364, 25, 30, -61, 0), (1371, 49, 57, -50, 0), (1381, 66, 75, -39, 0),
    (1394, 81, 90, -28, 0), (1409, 96, 101, -18, 0), (1426, 110, 109, -11, 0),
    (1440, 118, 114, -6, 0), (1451, 123, 116, -3, 0), (1463, 126, 118, 0, 0),
    (1475, 128, 117, 0, 0), (1487, 129, 116, 0, 0), (1505, 128, 114, 0, 0),
    (1522, 127, 115, 0, 0), (1541, 128, 119, 1, 0), (1560, 128, 119, 2, 0),
    (1583, 122, 115, 3, 0), (1604, 108, 106, 4, 0), (1628, 78, 84, 4, 0),
    (1640, 40, 55, 4, 0), (1644, 18, 31, 4, 0)
]


def relief(x, z):
    cheek = np.exp(-((np.abs(x)-65)/35)**2-((z-1462)/24)**2)
    orbit = np.exp(-((np.abs(x)-49)/29)**2-((z-1506)/21)**2)
    return -9*cheek + 5*orbit


def chin(x, z):
    return face_y(x, z, HEAD) + relief(x, z)


def portrait(g):
    b = "head"
    skull = stack(HEAD, n=44, power=POWER)
    x, y, z = skull.transpose(2, 0, 1)
    skull[:, :, 1] += relief(x, z)*(y<0)
    def peach(xyz):
        x, y, z = xyz.T
        blush = .84*np.exp(-((np.abs(x)-76)/33)**2-((z-1461)/21)**2)*(y<0)
        scurf = .25*np.maximum(0, 1-(z-1364)/65)
        pigment = mix(SKIN, "#ED6852", blush[:, None])
        return mix(pigment, "#935947", scurf[:, None]) * np.interp(z, [1364, 1410, 1535, 1570],
                                                                     [.74, 1, 1, .8])[:, None]
    g.part("face", b, peach, skull, "satin", crease=108, density=.68)
    for s in (-1, 1):
        axis = rot(s*28) @ rot(s*13, ey)
        g.blob("ears", b, "#ED986F", (s*128, -3, 1472), (26, 19, 39), n=16, m=9, axis=axis)
        g.blob("outer_ear", b, "#C4614A", (s*136, -18, 1475), (13, 7, 24),
               n=12, m=7, axis=axis)
        g.blob("outer_ear", b, "#F5A782", (s*130.5, -22, 1467), (7, 5, 12),
               n=10, m=6, axis=axis)
        eye(g, s)
    # A soft bridge widens over the end of a rounded, cold-reddened nose.
    bridge = [(1449, 10, 10, -129, 0), (1454, 23, 18, -135, 0), (1465, 30, 25, -137, 0),
              (1477, 27, 23, -134, 0), (1488, 20, 19, -125, 0), (1500, 14, 14, -117, 0),
              (1514, 12, 13, -110, 0), (1526, 15, 8, -109, 0)]
    def colour(xyz):
        return mix("#EC8663", SKIN, np.interp(xyz[:, 2:3], [1449, 1470, 1499], [.1, .22, 1.]))
    g.part("nose", b, colour, stack(bridge, n=20), "satin", crease=109)
    for s in (-1, 1):
        g.blob("nose", b, "#EA8966", [s*22, -131, 1459], (10, 12, 8), n=10, m=6)
        g.blob("nostrils", b, "#AD4939", [s*19, -147, 1456], (5, 4, 2.9),
               n=9, m=5, axis=rot(25, ex), detail=True)
    smile(g)
    hair(g)


def eye(g, s):
    b = "head"
    x, z = s*47, 1502
    centre = a0([x, chin(x, z)-.2, z])
    eye_axis = rot(s*16)
    # Warm whites and an iris in two tones. The high catchlights point to the same window.
    g.blob("eyes", b, "#FFF2DB", centre, [25, 16, 26], "lacquer", n=20, m=12, axis=eye_axis)
    iris = centre + [s*1, -14.1, .8]
    g.blob("iris", b, "#271D26", iris, [16, 6, 19], "lacquer", n=18, m=10, axis=eye_axis)
    g.blob("iris", b, "#8C4B25", iris+[s*.6, -2.2, -1], [13.8, 5.7, 16],
           "lacquer", n=16, m=10, axis=eye_axis)
    g.blob("pupils", b, "#1C1820", iris+[s*.4, -5.8, 1.8], [10.7, 4.5, 13.5],
           "lacquer", n=16, m=10, axis=eye_axis)
    g.blob("catchlight", b, "#FFFFFF", iris+[-4, -10, 8], [4.9, 2.3, 5.2],
           "lacquer", n=10, m=6)
    g.blob("small_glints", b, "#F9D494", iris+[5.4, -8.6, -7.4], [2, 1.4, 2],
           "lacquer", n=8, m=5, detail=True)
    lid = [(s*u, y, h) for u,y,h in [(-24, -2, 7), (-17, -7, 18), (-6, -8, 24),
                                      (6, -8, 24), (18, -6, 17), (25, -2, 5)]]
    g.cord("lashes", b, HAIR, centre+a0(lid) @ eye_axis.T, [1.9, 3, 3.6, 4, 3.6, 1.8],
           "satin", ref=ey, n=8)
    # Separate arch heights give the expression a touch of curiosity.
    arc = [(18, 1534), (27, 1540), (43, 1546), (57, 1547), (73, 1541), (84, 1535), (91, 1529)]
    eyebrow = []
    for x0, z0 in arc:
        z0 += (-3 if s>0 else 4) + (x0-49)*s*.06
        eyebrow.append((s*x0, chin(x0, z0)-5, z0))
    g.cord("brows", b, HAIR, eyebrow, [4, 7, 8.4, 8.8, 7, 4.4, 1.4],
           "satin", depth=[5, 6, 6.2, 6.5, 6, 4.4, 1.6], n=10, ref=ey)
    for j, (u, v) in enumerate([(60, 1457), (71, 1464), (81, 1455)]):
        g.blob("freckles", b, "#BE6346", (s*u, chin(u, v)-.8, v+s*j), (2.1, 1.8, 2.1),
               n=7, m=4, detail=True)


def smile(g):
    b = "head"
    # A curved opening, ivory teeth within it and a narrow lower lip.
    t = np.linspace(-1, 1, 18)
    def arc(xs, z0, h, y0, v, label, col):
        w = np.maximum(.05, (1-t**2)**.76)
        z = z0+h*t**2
        x = xs*t
        path = np.column_stack((x, chin(x, z)-y0, z))
        g.cord(label, b, col, path, v*w, "satin", n=10, depth=4*w+1.6, ref=ey)
    arc(45, 1398, 21, 1.4, 6.2, "lip", "#CD7354")
    arc(55, 1411, 17, 3.1, 13.4, "smile", "#641F2A")
    arc(49, 1417, 10, 6.6, 7.2, "teeth", "#FFF1CC")
    arc(29, 1401, 5.6, 6.7, 3.7, "tongue", "#DF746C")
    # Brushed ends curl up just above the smile.
    for s in (-1, 1):
        sweep = [(1, -134, 1438), (11, -135, 1440), (22, -135, 1440), (38, -132, 1436),
                 (53, -126, 1434), (66, -118, 1436), (77, -107, 1442), (83, -100, 1451)]
        sweep = a0(sweep)*[s, 1, 1]
        g.cord("moustache", b, HAIR, sweep, [6, 14, 16, 15, 12, 9, 6, 1.6], "satin",
               depth=[8, 15, 18, 19, 15, 13, 10, 3], n=12, ref=ey)
        lock = a0([(s*x, y, z) for x, y, z in [
            (12, -149, 1444), (27, -152, 1442), (43, -150, 1437), (57, -139, 1438), (69, -128, 1441)
        ]])
        g.cord("whiskers", b, "#734333", lock, [1, 2, 2.1, 1.8, .6], "satin", detail=True)


def hair(g):
    b = "head"
    n = 32
    u,v = polar(n)
    # The nape sits much lower than the fringe.
    edge = 1464 - 92*v + 16*np.abs(u) + 3*np.sin(u*16)
    layers = []
    for t, radius in zip([0, .05, .16, .37, .66, .86, 1], [105, 125, 135, 138, 138, 127, 84]):
        z = edge*(1-t)+1620*t
        layers.append(np.column_stack((u*radius, v*radius*.91+12, z)))
    g.part("hair", b, HAIR, layers, "satin")
    for s in (-1, 1):
        side = a0([[s*x, y, z] for x, y, z in [
            (115, -38, 1463), (118, -44, 1485), (119, -46, 1515),
            (113, -54, 1542), (103, -64, 1575)
        ]])
        g.cord("hair", b, HAIR, side, [6, 13, 17, 21, 23], "satin", n=10,
               depth=[10, 17, 23, 27, 31], ref=ey)
        for j in range(3):
            g.blob("curls", b, "#57332A", (s*(120-18*j), 47+27*j, 1457-14*j),
                   (22+4*j, 24, 52-6*j), n=12, m=7, axis=rot(s*22, ey))
    lock = [(-65, -105, 1588), (-81, -102, 1570), (-98, -94, 1558),
            (-113, -77, 1541), (-115, -70, 1528)]
    g.cord("hair", b, "#563126", lock, [17, 23, 19, 13, 2], "satin", n=12, ref=ey)



def satchel(g, grip, across):
    """The hand pose supplies the handle's centre and angle. The case hangs vertically.
    The frame is at the right_grip socket, coordinates in millimetres.
    """
    bone = "right_hand"
    leather = "#90482F"
    edge = "#522921"
    patina = "#C87F49"
    gold = mix(g.p.brass, "#9D552B", .23)
    # u crosses the flap, v points from its outside to the porter's leg.
    frame = rot(-79)
    def place(xyz):
        return a0(xyz) @ frame.T + grip

    def weather(xyz):
        u, v, z = ((xyz-grip) @ frame).T
        light = np.interp(z, [-315, -292, -235, -130, -98, -76],
                          [.46, .92, 1, 1.08, .77, .74])
        scuff = (.3*(np.abs(u)/175)**6 + .15*((z+193)/115)**4)
        wrinkle = .055*np.sin(.13*u+.089*z) + .03*np.cos(.17*v-.14*z)
        return mix(leather, patina, np.clip(scuff+wrinkle, 0, .42)[:, None])*light[:, None]

    def welt(label, colour, path, radius, mat="satin", **opts):
        g.cord(label, bone, colour, place(path), radius, mat, **opts)

    # A bowed soft case, with leather deepening over the bottom edge.
    def section(z, rx, ry, radius, drift=0):
        uv = a0(geom.profile_rounded_rect(2*rx, 2*ry, radius, corner_steps=5))
        return np.column_stack((uv[:, 0], uv[:, 1]+drift, z + 0*uv[:, 0]))
    case = a0([section(*row) for row in [
        (-307, 142, 45, 21), (-303, 154, 55, 23), (-294, 160, 61, 22),
        (-272, 163, 62, 24), (-235, 162, 60, 21), (-199, 161, 58, 20),
        (-146, 157, 55, 16), (-111, 156, 50, 17), (-99, 150, 46, 15),
        (-96, 138, 38, 12)
    ]])
    g.part("bag_case", bone, weather, place(case), "satin", key="carried_case")
    g.cord("bag_piping", bone, edge, place(case[2]), 3.8, "satin", loop=True, ref=ez)
    # An arched lid over a projecting flap. The flap curves down between the catches.
    lid = a0([section(*row) for row in [
        (-131, 157, 54, 20), (-126, 164, 60, 20), (-108, 164, 60, 20),
        (-94, 162, 56, 20), (-88, 155, 49, 18), (-85, 146, 38, 15)
    ]])
    g.part("bag_lid", bone, weather, place(lid), "satin")
    u, v = polar(24, .51)
    flap = []
    for z, width, inset, drop_by in [(-189, 134, -62, 18), (-185, 147, -63, 18),
                                     (-169, 157, -63, 13), (-136, 160, -61, 4),
                                     (-119, 160, -57, 1), (-105, 156, -53, 0)]:
        flap.append(np.column_stack((u*width, inset+7*v-2*(1-u*u), z-drop_by*(1-u*u))))
    g.part("bag_flap", bone, weather, place(flap), "satin", crease=69, curved_base=True)
    # Turned edge and hand-stitched seam.
    u = np.linspace(-141, 141, 19)
    hem = np.column_stack((u, -72.8+5*(u/141)**2, -202+16*(u/141)**2))
    welt("bag_piping", edge, hem, 3.1, ref=ez)
    for x in range(-129, 131, 15):
        z = -195+18*(x/141)**2
        y = -72+3*(x/141)**2
        welt("bag_stitches", "#DAA36F", [(x-4, y, z-x*.007), (x+4, y, z+x*.007)],
             1.1, "wool", n=4, detail=True)
    # Two burnished straps and rolled brass buckles on the front.
    for sign in (-1, 1):
        x = sign*89
        band = [(x, -35, -96), (x, -53, -98), (x, -62, -108),
                (x, -67, -125), (x, -70, -146), (x, -73, -177),
                (x, -73, -199), (x, -67, -218), (x, -65, -249), (x, -64, -263)]
        welt("bag_straps", edge, band, [5, 5, 5, 5, 5, 5, 5, 5, 5, 3],
             n=12, ref=frame[:, 0], depth=[16, 16, 16, 16, 16, 16, 16, 16, 15, 7], power=.62)
        outline = a0(geom.profile_rounded_rect(41, 34, 6, corner_steps=3))
        buckle = np.column_stack((x+outline[:, 0], -74-.21*outline[:, 1], -210+outline[:, 1]))
        welt("bag_buckles", gold, buckle, 3.8, "brass", ref=frame[:, 1], loop=True, n=8)
        welt("bag_buckles", gold, [(x, -72, -227), (x, -78, -206)], 3.1, "brass")
        for z, y in [(-244, -71), (-143, -76)]:
            g.blob("bag_buckles", bone, gold, place((x, y, z)), (5.5, 4, 5.5),
                   "brass", axis=frame, n=8, m=5)
        # Side gussets with rubbed raised seams.
        path = [(sign*(x0+1.7), v, z) for x0, v, z in [
            (156, -27, -126), (163, -29, -225), (163, -29, -270), (162, -20, -283),
            (162, 0, -287), (162, 20, -283), (163, 29, -270), (163, 29, -225), (156, 27, -126)
        ]]
        welt("bag_gussets", edge, path, 3.5, n=8, ref=frame[:, 0])
        # Flared mounting pads and handle posts.
        pad = a0([section(-88, 25, 17, 5), section(-80, 25, 17, 5),
                  section(-77, 21, 14, 5)])+[sign*91, 0, 0]
        g.part("bag_mounts", bone, edge, place(pad), "satin")
        g.blob("bag_mounts", bone, gold, place((sign*91, 0, -75)),
               [14, 11, 10], "brass", axis=frame, n=10, m=6)

    # The handle continues along the curl of the fingers, then turns down to its studs.
    arch = [place([-91, 0, -74]), place([-91, 0, -51]), place([-82, 0, -34]),
            grip-65*across, grip-49*across, grip, grip+51*across, grip+66*across,
            place([81, 0, 11]), place([91, 0, -8]), place([91, 0, -37]), place([91, 0, -74])]
    widths = [8, 9, 9, 10, 12, 12, 12, 10, 9, 9, 9, 8]
    g.cord("bag_handle", bone, LEATHER, arch, widths, "satin", n=12, ref=ex, key="handle_in_hand")
    # Scuffed leather on the outward corners, and a little pressed mountain emblem.
    for x, z, length in [(-132, -272, 17), (-127, -277, 7), (110, -262, 22), (48, -255, 7)]:
        welt("bag_wear", patina, [(x, -62, z), (x+length*.6, -62.5, z+2),
                                  (x+length, -62, z+5)], [.6, 1.3, .4], detail=True)
    mark = [(-24, -71, -151), (-10, -70, -133), (0, -72, -144),
            (11, -70, -129), (25, -71, -151)]
    welt("bag_emblem", gold, mark, 2.6, "brass", ref=frame[:, 1])
    welt("bag_emblem", gold, [(-24, -72, -157), (0, -73, -157), (24, -72, -157)], 2, "brass")



def cap(g):
    b = "head"
    gold = g.p.brass
    wool = g.p.coat
    band = stack([(1567, 128, 122, 0, 0), (1571, 139, 133, 0, 0),
                  (1609, 143, 137, 0, 0), (1616, 139, 132, 0, 0)], n=32, power=.93)
    band[:, :, 2] += band[:, :, 0]*.022
    g.part("cap_band", b, DARK, band, "wool")
    for i in (1, 2):
        g.cord("cap_piping", b, gold, band[i], 3.8, loop=True, ref=ez)
    crown = stack([(1602, 136, 130, 0, 0), (1610, 145, 139, 0, 0), (1639, 163, 154, -2, 0),
                   (1651, 164, 156, -3, 0), (1661, 160, 154, -2, 0), (1670, 150, 143, -2, 0),
                   (1680, 116, 110, 0, 0), (1687, 64, 62, 0, 0), (1689, 26, 25, 0, 0)],
                  n=32, power=.94)
    factor = np.clip((crown[:, :, 2]-1600)/46, 0, 1)
    crown[:, :, 2] += .028*crown[:, :, 0] - .167*crown[:, :, 1]*factor
    def dye(xyz):
        x,y,z = xyz.T
        value = np.interp(z+.167*y-.028*x, [1608, 1644, 1651, 1680], [.65, 1, 1.14, 1])
        return rgb(wool)*value[:, None]
    g.part("crown", b, dye, crown, "wool", crease=85)
    g.cord("cap_piping", b, gold, crown[3], 3.4, loop=True, ref=ez)
    g.blob("crown", b, DARK, [0, 0, 1687], [13, 13, 7], "wool", n=12, m=5)
    # Curved peak with a turned-down edge.
    peak = stack([(1567, 124, 95, -93, 0), (1570, 130, 101, -93, 0),
                  (1579, 130, 101, -93, 0), (1582, 125, 96, -93, 0)], n=32)
    xx, yy = peak[:, :, 0], peak[:, :, 1]
    peak[:, :, 2] += (yy+118)*.18 - (xx/129)**2*11 + xx*.02
    g.part("peak", b, "#2C2327", peak, "lacquer", crease=45)
    g.cord("peak", b, "#C98946", peak[1]+[0, 0, 2], 2, ref=ez, loop=True)
    # Down-curving patent strap, pinned at the sides of the band.
    angles = np.linspace(-1.3, 1.3, 23)
    strap = np.column_stack((143*np.sin(angles), -142*np.cos(angles), 1589+6*np.abs(np.sin(angles))))
    g.cord("strap", b, LEATHER, strap, 5, "lacquer", n=10, ref=ez, depth=9, power=.66)
    braid = strap * [1.032, 1.032, 1]
    braid[[0, -1], 1] -= 4
    g.cord("strap", b, gold, braid, 2.7, ref=ez)
    for s in (-1, 1):
        g.blob("strap", b, gold, (s*139, -40, 1594), (8, 14, 14), "brass", n=12, m=6)
    # The mountain line emblem is a miniature enamel medallion with paired wings.
    plane = rot(24, ex)
    def badge(xyz):
        return a0([0, -159, 1644]) + a0(xyz) @ plane.T
    for s in (-1, 1):
        for i, end in enumerate([74, 61, 47]):
            path = [(s*18, 0, 9-10*i), (s*36, 2, 10-10*i), (s*(end-7), 8, 15-10*i),
                    (s*end, 12, 19-10*i)]
            g.cord("wings", b, gold, badge(path), [4, 4.4, 4.3, 2], n=6, ref=ey)
    g.blob("badge", b, gold, badge([0, 0, 0]), [28, 10, 28], "brass", axis=plane, n=20, m=9)
    g.blob("badge", b, "#9D2924", badge([0, -7, 0]), [22, 7, 22], "lacquer", axis=plane, n=18, m=8)
    glyph = [(-16, -12, -7), (-6, -14, 8), (0, -14, 0), (6, -14, 10), (16, -12, -7)]
    g.cord("badge", b, CREAM, badge(glyph), 2.5, "satin", n=6, ref=ey)
    g.cord("badge", b, gold, badge([(-13, -12, -10), (0, -13, -10), (13, -12, -10)]),
           2, ref=ey)


def build(p):
    g = Portrait(p)
    skeleton(g)
    for side, s in [("right", -1), ("left", 1)]:
        trousers(g, side, s)
        boot(g, side, s)
        sleeve(g, side, s)
        hand(g, side, s)
    coat(g)
    scarf(g)
    portrait(g)
    cap(g)
    satchel(g, *g.grip)
    return g.finish()
