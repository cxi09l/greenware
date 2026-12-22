"""Heads, faces, ears, neck and hair for Redline and Afterglow.

    from head import head
    head(surfaces, M, subject, body, body_faces)

queues every head part on the wardrobe.Surfaces collector (in figure()'s frame), skinned
by explicit weights: the head, face, ears and hair follow 'head'; the neck join blends
from 'neck' to 'head'. M holds the figure's landmarks in mm (+Z up, front -Y). The face is
authored in head space (mm about M['head'], +X character left, +Y up, +Z toward the face).
shape_neck() lifts the body neck into the jaw before the head is added.

Redline: square jaw, heavy brow, narrow amber eyes in a sideways glance, a half smile, two
scars across his right brow and nose bridge, and a tall raked black mane.
Afterglow: softer oval face, large teal eyes with winged liner, freckles, an open smile,
a silver cuff on her left ear and an asymmetric magenta bob over a shaved left temple.

Colour lives in materials and vertex colours; there are no textures.
"""
import numpy as np
from greenware.retopology import project_surface
from headform import PI, Curve, Face, P, Sheet, bell, clamp, ease, lerp, linear, mix, seeded
from eyes import POSE, eyes
from hair import hair
from outfits import neck_share


def materials(surfaces, f):
    """Every material the head uses, defined once per asset."""
    rows = [
        # name, base colour, roughness, extra
        ('face_skin', '#ffffff', .6 if f else .55, {}),
        ('lid', '#efa27f' if f else '#e19a6f', .54, {}),
        ('lower_lid', '#ffffff', .6, {}),
        ('upper_lid', '#c56f56' if f else '#985432', .55, {}),
        ('crease', '#9f4942' if f else '#7b3828', .74, {}),
        ('eye_ink', '#190f19', .78, {}),
        ('lip_line', '#38151b', .76, {}),
        ('fine_line', '#482127', .76, {}),
        ('eye_wet', '#f6c7ac', .2, {}),
        ('eye_white', '#f4e7e3' if f else '#dfc8b6', .38, {}),
        ('iris', '#ffffff', .35, {}),
        ('pupil', '#ffffff' if f else '#160f1a', .24 if f else .22, {}),
        ('catchlight', '#fff4e4', .2, dict(glow='#fff4e4', glow_strength=1.)),
        ('eye_glint', '#ffffff', .25, dict(glow='#9fe9df', glow_strength=.45)),
        ('eye_corner', '#ffffff', .31, {}),
        ('lash', '#1a101a', .83, {}),
        ('brow', '#291421' if f else '#21151b', .8, {}),
        ('teeth', '#ffffff', .34, {}),
        ('lip_upper', '#bb5150' if f else '#c27250', .5, {}),
        ('lip_lower', '#e87766' if f else '#e39c77', .41, {}),
        ('mouth_inside', '#391526', .83, {}),
        ('tongue', '#a94752', .44, {}),
        ('ear', '#ffffff', .56, {}),
        ('ear_fold', '#914234' if f else '#803723', .63, {}),
        ('ear_hollow', '#652e2a' if f else '#55271f', .69, {}),
        ('ear_cuff', '#ede8ef', .21, dict(metallic=.65)),
        ('freckle', '#9a4a3e', .67, {}),
        ('freckle_pale', '#ce7153', .61, {}),
        ('scar', '#f1ac80', .64, {}),
        ('scar_edge', '#693127', .68, {}),
        ('hatch', '#a24a43' if f else '#8f4931', .75, {}),
        ('hatch_soft', '#bd624d' if f else '#b8704b', .75, {}),
        ('glimmer', '#ffcba7' if f else '#f6ba88', .56, {}),
        ('hair', '#ffffff', .5 if f else .56, {}),
        ('hair_roots', '#281827' if f else '#15111b', .7, {}),
        ('neck_skin', '#ffffff', .6 if f else .55, {}),
    ]
    for name, colour, rough, extra in rows:
        surfaces.material(name, base_color=colour, roughness=rough, double_sided=True, **extra)


def skull(sheet, F):
    # Columns crowd around the face; the back of the head needs far fewer.
    n, index = 256, [0]
    while index[-1] < n:
        d = abs(index[-1] / n - .5)
        index.append(min(n, index[-1] + (2 if d < .185 else 3 if d < .26 else 6)))
    us = np.array(index) / n
    sheet.patch('face', 'face_skin', n, 214, F.head_point, us=us, step=(1, 3),
                colour=lambda u, v, q: F.colour(q[..., 0], q[..., 1], np.abs(u - .5) < .315))


def scratch(sheet, F, group, mat, points, width, depth=.35):
    """A painted mark laid on the face along a 2D path."""
    path = Curve(points)
    n = len(points) * 7

    def point(u, v):
        t = u[0]
        p, d = path.point(t), path.tangent(t)
        w = (v - .5) * width * np.maximum(0, np.sin(PI * u)) ** .45
        x, y = p[:, 0] - d[:, 1] * w, p[:, 1] + d[:, 0] * w
        return P(x, y, F.face(x, y) + depth)
    sheet.patch(group, mat, n, 2, point, step=(2 if len(points) > 3 else 3, 1))


def decal(sheet, F, mat, x, y, w, h, offset=.24, rotation=0.):
    def point(u, v):
        a = (2 * u - 1) * w
        b = (2 * v - 1) * h * np.sqrt(np.maximum(0, 1 - (2 * u - 1) ** 2))
        xx = x + a * np.cos(rotation) - b * np.sin(rotation)
        yy = y + a * np.sin(rotation) + b * np.cos(rotation)
        return P(xx, yy, F.face(xx, yy) + offset)
    sheet.patch('markings', mat, 9, 3, point, step=(2, 1))


def mouth(sheet, F, pose):
    f, face, lipY = F.f, F.face, F.lipY
    smile = pose['smile']

    def seal(t):
        a = np.abs(t)
        rnd = np.maximum(0, 1 - a * a)
        lift = smile * ((5.36 if f else 3.4) * a ** 2.2 + (1.26 if f else -1.95) * t)
        smirk = smile * (.51 * bell((t - .91) / .19) if f else 2.5 * bell((t + .98) / .17) - .43 * bell((t - .89) / .32))
        centre = lipY + lift + smirk + (.68 if f else 1.99) * np.cos(PI * t) + (.12 if f else .15) * np.sin(4 * PI * t) + (.04 if f else 1.34)
        gap = (4.81 if f else 0.) * rnd ** .85
        return centre - gap * .72, centre + gap * .28

    def lip(t, y, z):
        x = t * ((22.14 if f else 26.82) + smile * 2.2) + (.96 if f else -3.51)
        return P(x, y, face(x, y) + z)

    def opening(u, v):
        lo, hi = seal(2 * u - 1)
        return lip(2 * u - 1, mix(lo - .42, hi + .42, v), .6)
    sheet.patch('mouth', 'mouth_inside', 54, 7, opening, step=(2, 2))

    def tongue(u, v):
        t = (2 * u - 1) * .66
        lo, hi = seal(t)
        return lip(t, lo + v * (hi - lo) * .27 * (1 - t * t), .79)
    sheet.patch('mouth', 'tongue', 24, 5, tongue, step=(2, 2))
    for i in range(6):
        def tooth(u, v, i=i):
            t = (i + u - 3) * .231
            lo, hi = seal(t)
            h = np.minimum(5.7, (hi - lo) * .75 * (.91 + .095 * np.sin(PI * u)))
            return lip(t, mix(hi - h, hi, v), .98 + .18 * np.sin(PI * u))

        def shade(u, v, q, i=i):
            return lerp(np.broadcast_to(linear('#fff6f8'), u.shape + (3,)), linear('#673747'),
                        clamp(.47 * v * v + .71 * np.abs((i + u - 3) / 3) ** 2 + .095 * (1 - np.sin(PI * u))))
        sheet.patch('mouth', 'teeth', 8, 4, tooth, colour=shade, step=(2, 2))

    def lip_surface(t, v, upper):
        lo, hi = seal(t)
        a = np.abs(t)
        full = np.maximum(0, 1 - a * a) ** .68
        if upper:
            height = (6.78 if f else 2.2) * (1 - .25 * bell(t / .153) + .16 * bell((a - .27) / .16))
        else:
            height = 9.5 if f else 3.54
        y = (hi if upper else lo) + (1 if upper else -1) * v * height * full
        bulge = (2.3 if upper else 2.76) if f else 1.45
        return lip(t, y, .29 + (bulge * np.sin(PI * v) + 1.14 * (1 - v)) * full)
    for upper in (True, False):
        sheet.patch('mouth', 'lip_upper' if upper else 'lip_lower', 64, 7,
                    lambda u, v, up=upper: lip_surface(2 * u - 1, v, up), reverse=not upper, step=(2, 2))

        def seam(u, v, up=upper):
            t = 2 * u - 1
            lo, hi = seal(t)
            return lip(t, (hi if up else lo) + (v - .5) * (1.17 if up else .68) * (1 + np.abs(t) * .58), 1.93)
        sheet.patch('mouth', 'lip_line', 64, 2, seam, step=(2, 1))
        if f and not upper:
            for a, b in [(-.34, -.12), (-.063, .005), (.039, .134)]:
                def glint(u, v, a=a, b=b):
                    q = lip_surface(mix(a, b, u), .38 + .19 * v * np.sin(PI * u), False)
                    q[..., 2] += .22
                    return q
                sheet.patch('mouth', 'eye_wet', 10, 2, glint, reverse=True, step=(2, 1))
    for side in (-1, 1):
        def corner(u, v, side=side):
            t = side * (.88 + .16 * u)
            lo, hi = seal(t)
            return lip(t, mix(lo, hi, .5) + (v - .5) * 2.62 * np.sin(PI * u) ** .59 + (1.15 if f else .66) * u * u, 1.95)
        sheet.patch('mouth', 'fine_line', 15, 2, corner, reverse=side < 0, step=(2, 1))

        def dimple(u, v, side=side):
            t = side * (.9 + .154 * u)
            lo, hi = seal(t)
            return lip(t, mix(lo, hi, .5) + (v - .31) * 2.8 * np.sin(PI * u) ** .5 + 1.1 * u, 1.1)
        sheet.patch('mouth', 'crease', 10, 3, dimple, reverse=side < 0, step=(2, 1))
    if not f:
        def under(u, v):
            x = (2 * u - 1) * 14.7
            lo = seal(x / 28)[0]
            y = lo - 9.3 - (2 * v - 1) * 2.17 * np.sin(PI * u)
            return P(x, y, face(x, y) + .28)
        sheet.patch('mouth', 'crease', 27, 3, under, reverse=True, step=(2, 1))
    for i in range(9):
        x = (i - 4) * 2.4

        def accent(u, v, x=x):
            xx = x + u * 3.8 + (v - .5) * .36 * np.sin(PI * u)
            y = lipY - (13 if f else 10) - .021 * x * x - 1.9 * u
            return P(xx, y, face(xx, y) + .44)
        sheet.patch('mouth', 'hatch_soft' if i % 2 else 'hatch', 8, 1, accent, step=(2, 1))


def markings(sheet, F):
    f, eyeY = F.f, F.eyeY
    if f:
        rng = seeded(483)
        for s in (-1, 1):
            for i in range(39):
                x = s * (5 + rng() * 51)
                y = 83 + (rng() - .45) * 13 + (abs(x) / 56) ** 2 * 5
                w = .23 + .55 * rng() ** 1.9
                h = w * (.62 + .5 * rng())
                decal(sheet, F, 'freckle' if i % 3 == 0 else 'freckle_pale', x, y, w, h, .33, rng() * 1.8)
        for s in (-1, 1):
            scratch(sheet, F, 'markings', 'crease', [[s * 12.6, 76], [s * 14.25, 72.7], [s * 13.89, 70.2], [s * 13.21, 69.68]], .42)
    else:
        tracks = [
            [[-44, 131], [-43, 121], [-42, 118], [-42.6, 116], [-41.1, 112], [-41.6, 109], [-39.3, 103], [-38.5, 96]],
            [[-24, 77], [-17, 79], [-13, 80.7], [-9, 80.9], [-6, 82.6], [-2, 83], [1, 85], [5, 84.8], [11, 86.6], [15, 86.1], [19, 87.8]]]
        for k, track in enumerate(tracks):
            scratch(sheet, F, 'markings', 'scar_edge', track, 2.27 if k else 2.36, .66)
            scratch(sheet, F, 'markings', 'scar', track, 1.26 if k else 1.25, .89)
        scratch(sheet, F, 'markings', 'scar_edge', [[-42, 119], [-40, 117], [-38.5, 117]], .53, .8)
        scratch(sheet, F, 'markings', 'crease', [[15, 65], [17, 61], [17, 57], [15, 55]], .55)
        scratch(sheet, F, 'markings', 'crease', [[-56, 79], [-50, 71], [-49, 67], [-47, 57]], .38)
        scratch(sheet, F, 'markings', 'crease', [[-54, 46], [-52, 40], [-50, 35]], .34)
        for s in (-1, 1):
            scratch(sheet, F, 'markings', 'crease', [[s * 4, 114], [s * 6, 108], [s * 9, 103]], .73)
    rng = seeded(13071)
    if not f:
        for i in range(10):
            x, y = -56 + i * .83, 75 - i * .49 + rng()
            pts = [[x, y + 5], [x + 2.3, y + 1], [x + 4.39, y - 4 - rng() * 2]]
            scratch(sheet, F, 'markings', 'hatch' if i % 3 else 'hatch_soft', pts, .21 + rng() * .35, .33)
        for i in range(7):
            x, y = -55 + i * .43, 50 - 1.3 * i
            pts = [[x, y], [x + .87, y - 4], [x + 1.6, y - 6 - rng()]]
            scratch(sheet, F, 'markings', 'hatch_soft' if i % 3 else 'hatch', pts, .23, .38)
        for i in range(10):
            y, x = 123 + rng() * 5, -18 + i * .87
            scratch(sheet, F, 'markings', 'hatch_soft', [[x - 2.7, y], [x, y - 3], [x + 1.4, y - 5]], .27, .39)
        for s in (-1, 1):
            for i in range(5):
                scratch(sheet, F, 'markings', 'hatch', [[s * (7 + i * .75), 112], [s * (5 + i * .75), 107], [s * (6 + i * .62), 102]], .21, .47)
    for s in (-1, 1):
        for i in range(14):
            x, y = (33 + i * 1.33) * s, eyeY - 11 + .23 * i + rng() * 3
            scratch(sheet, F, 'markings', 'glimmer' if i % 3 else 'hatch_soft',
                    [[x, y], [x + s * 1.35, y + .75], [x + s * 2.3, y + 1.5]], rng() * .22 + .13, .45)
        if f:
            for i in range(4):
                x, y = s * (42 + i * 2.2), eyeY - 10 + rng() * 4.8
                decal(sheet, F, 'glimmer' if x > 0 else 'hatch_soft', x, y, .4, .38, .46)


def ears(sheet, F, step=3):
    """One continuous double-curved ear per side: rim, bowl, ridges and lobe in one thickness field."""
    f = F.f
    dark = linear('#8c3832' if f else '#783727')
    height, span = (24.4, 14.5) if f else (26.6, 15.72)
    for s in (-1, 1):
        base_y = 81.75 if f else 75.25

        def at(x, y, w):
            root = 1.95 * ease((-x - 3) / 10) + 3.24 * ease((-y - 11) / 13)
            sweep = .44 + .065 * ease((y + 7) / 31)
            out = np.sqrt(1 - sweep * sweep)
            return P(s * ((65.96 if f else 71.40) + x * sweep + w * out - root), base_y + y, 10 - x * out + w * sweep + .63 * root)

        def fold(x, y, r, n):
            high = ease((y + 16) / 19)
            ridge = bell((r - .871) / .132) * high
            bowl = bell((x + 1.8 + .13 * y) / 6.12) * bell((y + .34) / 8.15)
            hollow = bell((x + 3.62) / 2.72) * bell((y + 1.73) / 3.16)
            gap = bell((r - .671) / .102) * high * ease((x + 10) / 10)
            anti = bell((x - 5.18 + .035 * (y - .2) ** 2) / 2.76) * bell((y + 1.6) / 10.7)
            lower = bell((y - 8.19 + .48 * x) / 2.32) * bell((x - .5) / 5.7)
            fork = bell((x - 5.18 - .18 * (y - 6)) / 2.42) * bell((y - 9.95) / 5.8)
            fossa = bell((x - 1.98) / 3.8) * bell((y - 11.3) / 2.63)
            lobe = bell((y + 17.6) / 6.57) * bell((x + 3.94) / 7.85)
            flap = bell((x + 7.06 + .28 * y) / 2.76) * bell((y + .1) / 4.4)
            counter = bell((x - .1) / 3.98) * bell((y + 9.23 - .17 * x) / 3.03)
            notch = bell((x + 4.4) / 2.7) * bell((y + 6.59) / 2.3)
            root = bell((x + 6.8) / 5.48) * bell((y - 3.75 + .54 * x) / 2.31)
            pos, neg = ease(n / .32), ease(-n / .58)
            w = (.18 + n * 5.3 + pos * (4.7 * ridge - 3.38 * bowl - 1.4 * hollow - 1.14 * gap + 3.51 * anti + 1.98 * fork
                                        + 2.44 * lower - 1.1 * fossa + 1.37 * lobe + 4.0 * flap + 2.32 * counter + 3.08 * root - 1.6 * notch)
                 + neg * (1.51 * anti - 1.2 * lobe - .88 * ridge - 1.65 * bowl))
            shade = pos * (.77 * bowl + .34 * hollow + .48 * gap + .15 * fossa + .25 * notch - .04 * ridge) + neg * .105
            return w, shade

        def wide(y):
            return span + .124 * y - .66 * ease((-y - 6) / 12)

        def shift(y):
            return .159 * y + .8 * bell((y - 10) / 11) - .98 * bell((y + 14) / 7)

        def local(u, v):
            a, b = u * 2 * PI, PI * (.00002 + .99996 * v)
            n, r = np.cos(b), np.sin(b)
            y = np.cos(a) * height * r
            x = np.sin(a) * wide(y) * r + shift(y)
            w, shade = fold(x, y, r, n)
            return x, y, w, shade

        def ear(u, v):
            x, y, w, _ = local(u, v)
            return at(x, y, w)
        sheet.patch('ears', 'ear', 112, 92, ear, reverse=s < 0, step=(step, step),
                    colour=lambda u, v, q: lerp(np.broadcast_to(F.pigment, u.shape + (3,)), dark, clamp(local(u, v)[3])))

        def front(x, y, lift=0.):
            r = clamp(np.hypot((x - shift(y)) / wide(y), y / height))
            return at(x, y, fold(x, y, r, np.sqrt(1 - r * r))[0] + lift)

        def detail(points, width, mat):
            path = Curve(points)

            def point(u, v):
                t = u[0]
                p, d = path.point(t), path.tangent(t)
                w = width * (v - .5) * np.maximum(0, np.sin(PI * u)) ** .52
                return front(p[:, 0] - d[:, 1] * w, p[:, 1] + d[:, 0] * w, .23)
            sheet.patch('ears', mat, 36, 3, point, reverse=s < 0, step=(2, 1))
        detail([[-5.5, 3.1], [-2.97, 2.25], [-.19, .97], [.62, -1.76], [-.86, -4.65]], 1.48, 'ear_hollow')
        detail([[-7.68, 9.9], [-4.73, 14.8], [1.27, 16.68], [7.69, 15.73], [11.57, 11.17], [11.07, 4.72]], .86, 'ear_fold')
        detail([[-5.92, -4.88], [-4.58, -6.69], [-2.8, -6.86], [-1.2, -6.22]], .75, 'ear_fold')
        detail([[9.58, 4.38], [9.47, -1.79], [7.36, -6.55], [3.97, -10.49]], .54, 'ear_fold')
        detail([[-3.62, 12.42], [1.06, 10.88], [3.19, 9.01]], .55, 'ear_fold')
        if f and s == 1:
            for y in (4.68, 10.87):
                i = np.arange(33)
                ring = at(14.81 + 4.48 * np.cos(i * PI / 16), y + .96 * np.sin(i * PI / 16) + .53 * np.cos(i * PI / 16),
                          1.82 + 6.35 * np.sin(i * PI / 16))
                tube(sheet, 'ears', 'ear_cuff', ring, 1.34, 56, 14)


def tube(sheet, group, mat, points, radius, n, m):
    """A round tube along a path, with frames carried smoothly along it."""
    curve = Curve(points)
    t = np.arange(n + 1) / n
    c, d = curve.point_at(t), curve.tangent_at(t)
    normal = np.zeros_like(c)
    ref = np.cross(d[0], [0, 0, 1.])
    if np.linalg.norm(ref) < 1e-6:
        ref = np.cross(d[0], [1., 0, 0])
    normal[0] = ref / np.linalg.norm(ref)
    for j in range(1, n + 1):
        k = normal[j - 1] - d[j] * d[j].dot(normal[j - 1])
        normal[j] = k / np.linalg.norm(k)
    binormal = np.cross(d, normal)

    def point(u, v):
        j = np.round(v * n).astype(int)
        a = u * 2 * PI
        return c[j] + normal[j] * (radius * np.cos(a))[..., None] + binormal[j] * (radius * np.sin(a))[..., None]
    sheet.patch(group, mat, m, n, point, step=(2, 2))


def shape_neck(body, M, f):
    """Lift and shape the body neck so it meets the underside of the jaw.

    The body shell stops short of the jaw. This raises the cap, narrows the shaft and
    draws the shoulder slope down under the jaw. Points are design millimetres.
    """
    q = np.array(body, float, copy=True)
    pivot = np.asarray(M['head'], float)
    h = to_head(q, pivot)
    x, y, z = h.T
    a = np.abs(x)
    s = np.where(x >= 0, 1., -1.)
    region = (y <= 40) & (y >= -213) & (a <= (149 if f else 209))
    body_w = ease((y + 210) / 45) * ease(((149 if f else 209) - a) / 48)
    neck = ease((y + 154) / 116) * ease(((79 if f else 103) - a) / 54)
    cap = ease((y + 42) / 72) * ease(((74 if f else 90) - a) / 52)
    ahead = ease((z + 26) / 42)
    behind = ease((-z - 16) / 43)
    t = ease((y + 116) / 142)
    centre = (11 if f else 14) + t * (25 if f else 38)
    ridge = bell((a - centre) / (9 if f else 13))
    beside_shape = bell((a - centre - 16) / (9 if f else 12))
    envelope = ease((y + 170) / 37) * ease((27 - y) / 34)
    neck_line = ahead * envelope * (ridge + (.36 if f else .48) * beside_shape)
    ridge_h = neck_line * (3.7 if f else 9.6)
    throat_front = ahead * bell(a / (9 if f else 13)) * bell((y + (56 if f else 66)) / (15 if f else 19)) * (1.4 if f else 5.2)
    notch = ahead * bell(a / 14) * bell((y + (105 if f else 117)) / 18) * (3.5 if f else 6.9)
    collar_line = (bell((y + (115 if f else 127) - .15 * a - 4 * np.sin(a / 29)) / (9 if f else 11))
                * ease((a - 12) / 24) * ease(((146 if f else 190) - a) / 47) * ahead * (3.8 if f else 5.7))
    nape = behind * bell((y + 60) / 79) * (bell((a - 25) / 17) * (2.6 if f else 5.3) - bell(a / 11) * (1.6 if f else 3.7))
    trap = behind * bell((y + 13 + .64 * a) / (39 if f else 52)) * bell((a - 62) / 61) * (2.2 if f else 5.9)
    lift = (40 if f else 37) * cap
    slope = bell((y + 13) / 68) * ease(((75 if f else 105) - a) / 52)
    waist = bell((y + 12) / (68 if f else 80)) * ease(((113 if f else 168) - a) / (66 if f else 82))
    base = bell((y + 20) / 89) * ease((a - 19) / (38 if f else 63)) * body_w
    press = ease(((37 if f else 46) - z) / (95 if f else 134)) * bell((y + 7) / (58 if f else 68)) * ease(((109 if f else 150) - a) / (65 if f else 89))
    throat = ease((z + (58 if f else 88)) / (95 if f else 134)) * bell((y + 13) / 62) * ease(((71 if f else 113) - a) / 54)
    fan = (35 * ease((np.hypot(x, .75 * z) - 9) / 56) * ease((149 - a) / 79) * bell((y + 70) / 116) * bell((z + 34) / 74)) if f else 0.
    jaw_corner = (5.8 * ease(a / 36) * ease((77 - a) / 36) * bell((y - 7) / 39) * bell((z + 19) / 34)) if f else 0.
    under = y + lift - base * (0 if f else 24)
    under_jaw = (9 * ahead * bell(a / 27) * bell((y - 4) / 25) if f
                 else 12.5 * ahead * bell(a / 32) * ease((under + 29) / 53))
    head_back = (16 * ease((-z + 5) / 57) * bell((y - 9) / 28) * ease((82 - a) / 52)) if f else 0.
    collar = (3.4 * ease(a / 34) * bell((y + 39) / 38) * bell((a - 47) / 49)) if f else 0.
    dx = s * (jaw_corner + collar + ridge_h * .4 * t + neck * bell((y + 57) / 46) * ease(a / 31) * (.6 if f else 1.6)) - x * waist * (.14 if f else .22)
    dy = lift + (trap * .43 + collar_line * .24) * body_w - base * (0 if f else 24) + fan * ease((y + 210) / 45)
    dz = ((ridge_h + throat_front - notch + collar_line - nape - trap) * body_w + slope * (5 if f else 4)
          + (5 if f else 24) * press - (3 if f else 10) * throat + under_jaw - head_back)
    move = region & (body_w > 0)
    # Head space (x, y up, z toward the face) back to design (x, front -Y, z up).
    q[move, 0] += dx[move]
    q[move, 1] -= dz[move]
    q[move, 2] += dy[move]
    return q


def skin_tone(y, f):
    """One colour for all exposed skin, the face pigment, at any height y."""
    y = np.asarray(y, float)
    return np.array(np.broadcast_to(linear('#efa27f' if f else '#e19a6f'), y.shape + (3,)))


def to_head(q, pivot):
    """Design frame (mm, +Z up, front -Y) to head space (+Y up, +Z toward the face)."""
    d = np.asarray(q, float) - pivot
    return np.column_stack([d[:, 0], d[:, 2], -d[:, 1]])


def _slope(dz):
    return 1.09 * ease((dz + .22) / 1.13)


def _project(p, n, lo, step, origin, neutral):
    """A tilted radial chart. Rows stay level at the nape and tilt down under the jaw."""
    r = np.hypot(p[:, 0], p[:, 2] - origin)
    chart = np.empty_like(p)
    chart[:, 0] = n * .5 * (1 + np.arctan2(p[:, 0], origin - p[:, 2]) / PI)
    chart[:, 1] = (p[:, 1] + _slope((p[:, 2] - origin) / np.maximum(r, .001)) * (r - neutral) - lo) / step
    chart[:, 2] = r
    return chart


def _raster(grid, n, m, chart, faces):
    """Largest radius of the projected triangles at each chart sample."""
    for ia, ib, ic in faces:
        a, b, c = chart[ia], chart[ib], chart[ic]
        j0, j1 = max(0, int(np.ceil(min(a[1], b[1], c[1])))), min(m, int(np.floor(max(a[1], b[1], c[1]))))
        if j1 < j0:
            continue
        ax, bx, cx = a[0], b[0], c[0]
        if max(ax, bx, cx) - min(ax, bx, cx) > n * .5:
            ax += n if ax < n * .5 else 0
            bx += n if bx < n * .5 else 0
            cx += n if cx < n * .5 else 0
        i0, i1 = int(np.ceil(min(ax, bx, cx))), int(np.floor(max(ax, bx, cx)))
        if i1 < i0 or i1 - i0 > n * .4:
            continue
        d = (b[1] - c[1]) * (ax - cx) + (cx - bx) * (a[1] - c[1])
        if abs(d) < 1e-7:
            continue
        for j in range(j0, j1 + 1):
            for i in range(i0, i1 + 1):
                u = ((b[1] - c[1]) * (i - cx) + (cx - bx) * (j - c[1])) / d
                v = ((c[1] - a[1]) * (i - cx) + (ax - cx) * (j - c[1])) / d
                if u < -1e-4 or v < -1e-4 or u + v > 1.0001:
                    continue
                k = (i % n) + j * n
                grid[k] = max(grid[k], u * a[2] + v * b[2] + (1 - u - v) * c[2])


def junction(body, body_faces, skull, skull_faces, f, *, web=False):
    """A faded band over the jaw and the body neck.

    The middle of the band is a smoothed outer envelope of both surfaces. The edges tuck
    back inside them and fade out, so the join does not show as a ring.
    Returns head-space points, faces and RGBA colours.
    """
    n, m, lo, step, origin = 168, 110, -28., 1.2, -15.
    neutral = 54. if f else 60.
    length = (m + 1) * n
    skull_r, neck_r = np.zeros(length), np.zeros(length)
    raw, radius, fade = np.zeros(length), np.zeros(length), np.zeros(length)
    angle = (np.arange(n) / n * 2 - 1) * PI
    x_dir, z_dir = np.sin(angle), -np.cos(angle)
    tilt = _slope(z_dir)

    neck_chart = _project(body, n, lo, step, origin, neutral)
    # A raised shoulder can cross a forward ray. Keep samples near the neck axis.
    far = (neck_chart[:, 2] > (72 if f else 94)) & (body[:, 1] < 0)
    neck_chart[far, 1] = -999
    near = (np.abs(body[:, 0]) < (140 if f else 180)) & (body[:, 1] > -160) & (body[:, 1] < 70)
    body_faces = np.asarray(body_faces)
    body_faces = body_faces[np.all(near[body_faces], axis=1)]
    _raster(skull_r, n, m, _project(skull, n, lo, step, origin, neutral), np.asarray(skull_faces))
    keep = np.all(neck_chart[body_faces][:, :, 1] > -999, axis=1)
    _raster(neck_r, n, m, neck_chart, body_faces[keep])

    raw[:] = np.maximum(skull_r, neck_r)
    crossing, floor = np.zeros(n), np.zeros(n)
    for i in range(n):
        for j in range(m):
            k = j * n + i
            d, nxt = neck_r[k] - skull_r[k], neck_r[k + n] - skull_r[k + n]
            if d >= 0 and nxt < 0 and neck_r[k] > 15:
                crossing[i] = j + d / (d - nxt)
        for j in range(int(np.floor(crossing[i])) - 1, -1, -1):
            k = j * n + i
            if abs(raw[k] - raw[k + n]) > 5 or raw[k] < 15:
                floor[i] = max(floor[i], j + 1)
            if j < floor[i]:
                gradient = float(np.clip(raw[k + n] - raw[k + 2 * n], -.84, .84))
                raw[k] = max(16., raw[k + n] + gradient)

    kernels = [np.array([bell((i - band) / max(1, band * .68)) for i in range(band * 2 + 1)]) for band in range(24)]
    for i in range(n):
        near = tilt[i] / 1.09
        band = int(round(mix(17 if f else 20, 10 if f else 12, near)))
        kernel = kernels[band]
        centre = .5 * crossing[i] + .25 * (crossing[(i - 1) % n] + crossing[(i + 1) % n])
        bottom = max(floor[i], floor[(i - 1) % n], floor[(i + 1) % n])
        for j in range(m + 1):
            k = i + j * n
            distance = j - centre
            zone = 2.17 if distance < 0 else mix(1.91, 1.61, near)
            fade[k] = ease(min(j - bottom, m - j) / 10) * ease((band * zone - abs(distance)) / (band * 1.55))
            if not fade[k]:
                radius[k] = max(1., raw[k] - .32)
                continue
            total = smooth = 0.
            for d in range(-band, band + 1):
                w = kernel[band + d]
                smooth += raw[int(np.clip(j + d, 0, m)) * n + i] * w
                total += w
            radius[k] = mix(raw[k] - .38, smooth / total + .32, fade[k])

    # Soften around the neck, then place each sample on its tilted station.
    ring = radius.reshape(m + 1, n)
    radius = (ring * .5 + .25 * (np.roll(ring, 1, 1) + np.roll(ring, -1, 1))).ravel()
    y = lo + step * np.repeat(np.arange(m + 1), n) - np.tile(tilt, m + 1) * (radius - neutral)
    q = np.column_stack([np.tile(x_dir, m + 1) * radius, y, origin + np.tile(z_dir, m + 1) * radius])

    low = ease((y - mix(5 if f else 1, -5 if f else -15, np.tile(tilt, m + 1) / 1.09)) / 12)
    in_front = bell((np.tile(z_dir, m + 1) - .15) / .53)
    side = 1 - in_front * ease((y - (35 if f else 27)) / 14)
    fade *= low * side

    rgba = np.column_stack([skin_tone(y, f), fade])

    if web:
        from greenware.retopology import bridge_loops

        # Keep the chart seam and cardinal samples. Reduce the ring count only
        # after sampling the envelope and its original alpha field.
        rows = np.unique(np.r_[np.arange(0, m + 1, 3), m])
        columns = np.arange(0, n, 3)
        selected = (rows[:, None] * n + columns).ravel()
        rings = np.arange(len(selected)).reshape(len(rows), len(columns))
        pins = [(i, i) for i in range(len(columns) // 4, len(columns), len(columns) // 4)]
        faces = np.concatenate([
            bridge_loops(lower, upper, pins=pins, flip=True)
            for lower, upper in zip(rings[:-1], rings[1:])
        ])
        return q[selected], faces, rgba[selected]

    faces = []
    for j in range(m):
        for i in range(n):
            a, b = i + j * n, (i + 1) % n + j * n
            faces.extend([(a, a + n, b), (b, a + n, b + n)])
    return q, np.asarray(faces, int), rgba


def _normals(q, faces):
    a, b, c = q[faces].transpose(1, 0, 2)
    face = np.cross(b - a, c - a)
    total = np.zeros_like(q)
    for corner in range(3):
        np.add.at(total, faces[:, corner], face)
    return total / np.maximum(np.linalg.norm(total, axis=1), 1e-12)[:, None]


def _join_normals(q, faces, surfaces):
    """Shading normals for the neck band (head space, mm).

    Where the band lies on the skin it takes the normal of the surface under it, so the
    transparent overlap shades like that skin. Where it spans the crease under the jaw
    and stands clear of both surfaces, it keeps its own.
    """
    points, triangles, normals, base = [], [], [], 0
    for surface, f in surfaces:
        used, inverse = np.unique(f, return_inverse=True)
        p, f = surface[used], inverse.reshape(-1, 3)
        a, b, c = p[f].transpose(1, 0, 2)
        f = f[np.linalg.norm(np.cross(b - a, c - a), axis=1) > 1e-4]
        points.append(p)
        triangles.append(f + base)
        normals.append(_normals(p, f))
        base += len(p)
    points, triangles = np.vstack(points), np.vstack(triangles)
    under = project_surface(points * .001, triangles, q * .001, max_distance=1.)
    beneath = under.sample(np.vstack(normals), unit=True)
    clear = ease((under.distance_m * 1000 - .7) / 2.5)[:, None]
    mixed = beneath * (1 - clear) + _normals(q, faces) * clear
    return mixed / np.maximum(np.linalg.norm(mixed, axis=1), 1e-12)[:, None]


# The near level samples the head's surfaces this much more sparsely than the source.
COARSEN = dict(face=1.2, hair=1.3, ears=1.5, eyes=1.2, markings=1.3, mouth=1.2)


def head(surfaces, M, subject, body, body_faces, *, web=False):
    """Add the head, face, ears, neck join and hair for `subject` ('redline' or 'afterglow').

    `body` and `body_faces` are the relieved body in design millimetres. The neck join samples
    that surface and the skull. Returns the triangle count per group at full detail."""
    f = subject == 'afterglow'
    F = Face(f)
    materials(surfaces, f)
    sheet = Sheet(COARSEN if web else None)
    skull(sheet, F)
    eyes(sheet, F, POSE[subject])
    mouth(sheet, F, POSE[subject])
    markings(sheet, F)
    ears(sheet, F)
    hair(sheet, F, subject)
    pivot, hips = np.asarray(M['head'], float), np.asarray(M['hips'], float)

    def design(q):
        return pivot + np.c_[q[:, 0], -q[:, 2], q[:, 1]]

    def part(group, mat, q, faces, rgb):
        surfaces.part('hair_roots' if mat == 'hair_roots' else group, mat, (q - hips) * .001, faces,
                      colors=rgb, weights={'head': np.ones(len(q))}, crease_deg=60,
                      kind='hair' if group == 'hair' else 'face')
    sheet.emit(part, design)
    skull_q = np.vstack(sheet.buckets[('face', 'face_skin')][0])
    skull_f = np.vstack(sheet.buckets[('face', 'face_skin')][1])
    skin = to_head(body, pivot)
    q, faces, rgba = junction(skin, np.asarray(body_faces), skull_q, skull_f, f, web=web)
    faces = np.asarray(faces)
    beside = np.asarray(body_faces)
    close = (np.abs(skin[:, 0]) < 160) & (skin[:, 1] > -110) & (skin[:, 1] < 120)
    beside = beside[close[beside].all(axis=1)]
    normals = _join_normals(q, faces, [(skin, beside), (skull_q, skull_f)])
    normals = np.c_[normals[:, 0], -normals[:, 2], normals[:, 1]]
    design_q = design(q)
    share = neck_share(design_q[:, 2] - pivot[2])
    surfaces.part('neck', 'neck_skin', (design_q - hips) * .001, faces, colors=rgba, normals=normals,
                  weights={'neck': 1 - share, 'head': share}, crease_deg=60, kind='face')
    sheet.tris['neck'] = len(faces)
    return dict(sheet.tris)
