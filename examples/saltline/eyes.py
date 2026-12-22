"""Eyes, lids, lashes, brows and nostril marks for Redline and Afterglow.

Each eye is a stack of curved patches clipped to one lid opening: eye white, iris ring,
iris, pupil and painted highlights. Afterglow's large teal eyes carry a lit crescent and a
cluster of small reflections; Redline's narrow amber eyes carry two highlights.
"""
import numpy as np
from headform import PI, P, bell, clamp, ease, lerp, linear, mix

# The resting expression: a sideways glance with a slight smile.
POSE = {
    'redline': dict(blink=0., gazeX=-.32, gazeY=-.35, smile=.7, brow=0.),
    'afterglow': dict(blink=0., gazeX=.27, gazeY=-.32, smile=.82, brow=0.),
}


def eyes(sheet, F, pose, step=2):
    f, face, eyeY, eyeX, tip = F.f, F.face, F.eyeY, F.eyeX, F.tip
    blink, gazeX, gazeY, smile, raise_ = (pose[k] for k in ('blink', 'gazeX', 'gazeY', 'smile', 'brow'))
    col = linear
    S = (step, step)
    for side in (-1, 1):
        corner, span, radius = (12.7, 35.5, 10.26) if f else (15, 33, 5.52)

        def xAt(u):
            return side * (corner + span * u)

        def aperture(u, closure=blink):
            u = np.asarray(u, float)
            sinU = np.maximum(0, np.sin(PI * clamp(u))) ** (.80 if f else .76)
            centre = eyeY + (u - .5) * (4.95 if f else 6.2) + gazeY * .93 + (1.55 if f else 1.05)
            down = centre - (5.32 if f else 1.75) * sinU * ((.95 + .1 * u) if f else (1.06 - .14 * u))
            up = centre + ((9.91 if f else 3.22) - .52 * smile + .68 * raise_) * sinU * ((1.12 - .21 * u) if f else (1.13 - .24 * u))
            seam = centre - 3.7 * sinU if f else mix(down, up, .18) - 1.6 * sinU
            return mix(down, seam, closure), mix(up, seam, closure)

        def dome(u, y):
            x = xAt(u)
            w = clamp(1 - ((u - .5) * 2) ** 2)
            if f:
                middle = eyeY + 1.55 + (u - .5) * 4.95
                bowl = face(x, middle) + .67 + w * 7.07 - .034 * (y - middle) ** 2
                surface = face(x, y) + .49
                delta = mix(surface + .01, bowl, ease(w * 2.46)) - surface
                return surface + .5 * (delta + np.sqrt(delta * delta + .21))
            return face(x, y) + .47 + w * (4 + 2.3 * bell((y - eyeY) / 10))

        rev = side < 0

        def white(u, v, q):
            if f:
                c = lerp(col('#fff6ef'), col('#c88e8f'), .66 * np.abs(u - .5) ** 3 * 8)
                return lerp(c, col('#796781'), .65 * ease((v - .48) / .55) + .12 * ease((.12 - v) / .12))
            return lerp(np.broadcast_to(col('#fff9f6'), u.shape + (3,)), col('#896869'),
                        .44 * ease((v - .48) / .52) + .26 * np.abs(u - .5) ** 3 * 8)

        def white_point(u, v):
            lo, hi = aperture(u)
            y = mix(lo, hi, v)
            return P(xAt(u), y, dome(u, y))
        sheet.patch('eyes', 'eye_white', 40, 9, white_point, colour=white, reverse=rev, step=S)

        def iris_centre():
            x = eyeX - (1.45 if f else 3.27) + side * gazeX * 8.6
            lo, hi = aperture((x - corner) / span, 0 if f else blink)
            return x, mix(lo, hi, .501 if f else .52) + gazeY * (3.27 if f else 1.1)

        def disc(mat, size, offset, dx=0., dy=0., colour=None):
            r = radius * size
            n, m = ((88, 45) if f and mat == 'iris' and size < 1 else (46, 20) if f else (36, 17)) if size > .3 else (12, 6)

            def point(u, v):
                ax, ay = iris_centre()
                cx, cy = ax + side * dx, ay + dy
                x = cx + (u * 2 - 1) * r
                t = (x - corner) / span
                lo, hi = aperture(t)
                h = np.sqrt(np.maximum(0, 1 - (u * 2 - 1) ** 2)) * r * (1.038 if f else 1.03)
                y = mix(clamp(cy - h, lo, hi), clamp(cy + h, lo, hi), v)
                return P(side * x, y, dome(t, y) + offset)
            sheet.patch('eyes', mat, n, m, point, colour=colour, reverse=rev,
                        step=(max(1, round(n / 20)), max(1, round(m / 8))))

        if not f:
            dark, body, light = col('#42101c'), col('#d23d26'), col('#ef7246')

            def amber(u, v, q):
                a, b = iris_centre()
                x, y = q[..., 0] - side * a, q[..., 1] - b
                angle = np.arctan2(y, x)
                c = lerp(lerp(np.broadcast_to(dark, x.shape + (3,)), body, clamp(.5 - y / radius * .98)),
                         light, .6 * ease((-y / radius - .21) / .5))
                return c * (.94 + .15 * np.cos(27 * angle + 2 * np.sin(13 * angle)) + .05 * np.cos(65 * angle))[..., None]
            disc('eye_ink', 1, .18)
            disc('iris', .895, .31, colour=amber)
            disc('pupil', .473, .49)
            disc('catchlight', .093, .69, -1.65, 1.08)
            disc('catchlight', .045, .7, 3.1, -1.48)
        else:
            night, deep, mid, aqua = col('#09152a'), col('#10354a'), col('#0d797f'), col('#36c6ba')
            ice, foam, violet = col('#aeffed'), col('#edfff5'), col('#3b324c')
            sky, sun, pearl, blue = col('#506482'), col('#ffdd91'), col('#fff6e2'), col('#121428')

            def local(q):
                cx, cy = iris_centre()
                return (q[..., 0] - side * cx) / radius, (q[..., 1] - cy) / radius

            def teal(u, v, q):
                x, y = local(q)
                y = y / 1.038
                t, r = np.arctan2(y, x), np.hypot(x, y)
                lower, outer = ease((.24 - y) / .94), ease((r - .79) / .15)
                ray = t + .039 * np.sin(7 * t + 1.2 * r) + .012 * np.cos(17 * t - 2.6 * r) + .007 * np.sin(21 * r + 6 * t)
                band = .72 * bell((r - .66) / .22) + .28
                fibre = .23 * np.sin(ray * 35) + .16 * np.sin(ray * 57 + 2 * r) + .08 * np.cos(22 * ray + 3 * r) + .09 * np.sin(79 * ray)
                collar = bell((r - .498 - .028 * np.sin(13 * ray)) / .044)
                pool = bell((y + .593 + .47 * x * x + .016 * np.sin(22 * ray)) / .122) * bell((x - .04) / .8)
                spill = bell((r - .68 - .026 * np.cos(16 * ray)) / .13) * bell((x - .19) / .46) * ease((.08 - y) / .68)
                window = bell((x + .55) / .43) * bell((y - .167 + .11 * x) / .159)
                arc = bell((r - .818 - .014 * np.cos(9 * t)) / .021) * lower
                c = lerp(np.broadcast_to(night, x.shape + (3,)), deep, ease((.51 - y) / .62))
                c = lerp(lerp(lerp(lerp(lerp(c, mid, .86 * lower), aqua, .74 * ease((.03 - y) / .72)),
                                   ice, .52 * pool), sun, .42 * spill), ice, .32 * arc)
                c = c * ((1 + .4 * collar + fibre * band) * (.43 + .57 * band))[..., None]
                return lerp(lerp(c, night, .63 * outer + .37 * ease((.5 - r) / .19)), sky, .37 * window)

            def ring_tone(u, v, q):
                y = local(q)[1]
                return lerp(np.broadcast_to(night, y.shape + (3,)), mid, .37 * ease((-.12 - y) / .7))

            def pupil_tone(u, v, q):
                x, y = local(q)
                r = np.hypot(x, y)
                c = lerp(np.broadcast_to(blue, x.shape + (3,)), sky, .29 * bell((x + .27) / .35) * bell((y - .216 + .11 * x) / .136))
                return lerp(c, violet, .28 * bell((y + .32) / .12)) * (.22 + .67 * ease((r - .14) / .32))[..., None]
            disc('iris', 1, .19, colour=ring_tone)
            disc('iris', .921, .34, colour=teal)
            disc('pupil', .432, .49, colour=pupil_tone)

            def form(mat, dx, dy, rx, ry, angle, shape, tone, offset):
                def point(u, v):
                    cx, cy = iris_centre()
                    a = 2 * u - 1
                    h = ry * np.sqrt(np.maximum(0, 1 - a * a)) * (1 + shape * a)
                    x = cx + side * (dx + a * rx)
                    t = (x - corner) / span
                    lo, hi = aperture(t)
                    m = cy + dy + a * angle + shape * a * a * ry
                    y = mix(clamp(m - h, lo, hi), clamp(m + h, lo, hi), v)
                    return P(side * x, y, dome(t, y) + offset)
                sheet.patch('eyes', mat, 16, 6, point, colour=tone, reverse=rev, step=(2, 2))

            # A broken lit crescent beneath the pupil, painted onto the iris.
            def crescent(u, v):
                cx, cy = iris_centre()
                a, r = (u - .5) * 1.92, radius * .568
                x = cx + r * np.sin(a)
                t = (x - corner) / span
                lo, hi = aperture(t)
                ripple = .18 * np.sin(8 * a + .14) + .13 * np.cos(28 * a) + .12 * np.sin(17 * a - .86) + .06 * np.cos(43 * a)
                y = clamp(cy - r * np.cos(a) + ripple - 3.72 * (v - .5) * np.sin(PI * u), lo, hi)
                return P(side * x, y, dome(t, y) + .455)

            def crescent_tone(u, v, q):
                fib = .78 + .16 * np.sin(u * 61.3 + v * 1.9) + .09 * np.cos(u * 108.6 - .4) + .07 * np.sin(u * 181.2 + v * 3)
                crest = bell((v - .506 - .045 * np.sin(21 * u)) / .226) * bell((u - .532) / .38)
                heat = bell((u - .55) / .284) * bell((v - .51 + .055 * np.cos(31 * u)) / .175)
                flash = bell((u - .84) / .093) * bell((v - .38) / .183)
                trace = bell((v - .391 - .056 * np.cos(14 * u)) / .076) * np.sin(PI * u)
                c = lerp(lerp(lerp(teal(u, v, q), ice, .81 * crest * fib), sun, clamp(.9 * heat * fib)),
                         pearl, clamp((.82 * flash + .85 * trace) * fib))
                return c * (1 + .59 * crest * fib)[..., None]
            sheet.patch('eyes', 'iris', 84, 11, crescent, colour=crescent_tone, reverse=side > 0, step=(3, 2))

            def clear(u, v, q):
                return lerp(np.broadcast_to(col('#c1d4f3'), u.shape + (3,)), col('#fffdf7'), .48 + .48 * v)

            def glimmer(u, v, q):
                return lerp(np.broadcast_to(aqua, u.shape + (3,)), foam, .67 + .26 * v)

            def warm(u, v, q):
                return lerp(np.broadcast_to(sun, u.shape + (3,)), pearl, .45 + .45 * v)
            form('catchlight', -3.78, 2.69, 1.99, 1.17, .26, -.14, clear, .85)
            form('catchlight', -2.67, .63, .74, .52, -.12, .06, clear, .84)
            form('eye_glint', 5.7, -3.67, 1.53, .92, .7, .13, glimmer, .82)
            form('eye_glint', 3.84, -4.53, .44, .34, .25, .12, glimmer, .82)
            form('eye_glint', -1.25, -5.38, .88, .29, -.19, -.14, warm, .8)
            form('eye_glint', 1.92, -5.18, .37, .31, .19, -.13, warm, .78)
            form('eye_glint', -6.74, -2.7, .29, .21, -.42, .08, glimmer, .72)
            form('iris', -5.16, -3.95, .49, .35, -.12, .16, glimmer, .57)
            form('iris', 6.88, -1.26, .39, .31, .07, 0, glimmer, .57)

        def lid(u, v, upper):
            y0 = aperture(u)[1 if upper else 0]
            y = y0 + (1 if upper else -1) * v * (10 if upper else 6) * np.maximum(.01, np.sin(PI * u)) ** .6
            x = xAt(u)
            z = mix(dome(u, y0) + .74, face(x, y) + .09, ease(v)) + .45 * np.sin(PI * v)
            if f:
                floor = face(x, y) + .09 + .29 * np.sin(PI * v)
                d = z - floor
                z = floor + .5 * (d + np.sqrt(d * d + .19))
            return P(x, y, z)

        for upper in (False, True):
            lower_tone = None
            if f and not upper:
                def lower_tone(u, v, q):
                    c = lerp(np.broadcast_to(F.pigment, u.shape + (3,)), col('#b65656'), .68 * bell((v - .11) / .3) * np.sin(PI * u))
                    return lerp(c, col('#ffc69e'), .29 * bell((v - .46) / .17) * np.sin(PI * u))
            sheet.patch('eyes', 'upper_lid' if upper else ('lower_lid' if f else 'lid'), 42, 8,
                        lambda u, v, up=upper: lid(u, v, up), colour=lower_tone, reverse=(side < 0) == upper, step=S)

            def margin(u, v, up=upper):
                y0 = aperture(u)[1 if up else 0]
                r = np.maximum(0, np.sin(PI * u)) ** .56
                lift = ((.3 if up else .18) if f else .25)
                y = y0 + (v - lift) * r * (((3.74 if f else 2.02) * (u + .56)) if up else .83)
                q = lid(u, clamp(np.abs(y - y0) / (10 if up else 6)), up)
                return P(xAt(u), y, np.maximum(q[..., 2], dome(u, y0)) + (1.3 if up else 1.04))
            sheet.patch('eyes', ('lash' if f else 'eye_ink') if upper else 'eye_wet', 48, 3, margin, reverse=rev, step=(2, 1))

            def crease(u, v, up=upper):
                t = .04 + .94 * u
                h = (((.68 if f else .72)) if up else .17) + (v - .5) * (.073 if up else (.098 if f else .132))
                q = lid(t, h, up)
                q[..., 2] += .26
                return q
            sheet.patch('eyes', 'crease' if upper else 'fine_line', 40, 2, crease, reverse=(side < 0) == upper, step=(2, 1))
            if f and not upper:
                for i in range(5):
                    a = .622 + .065 * i

                    def lower_lash(u, v, a=a, i=i):
                        t = a + (.032 + .009 * i) * u
                        q = lid(t, .16 + .23 * u, False)
                        q[..., 1] += .19 - .7 * u * u + (v - .5) * (.29 + .041 * i) * (1 - u) ** 1.14
                        q[..., 2] += .44 + 1.07 * u
                        return q
                    sheet.patch('eyes', 'fine_line', 8, 2, lower_lash, reverse=rev, step=(2, 1))

        # The outer wing of the lash line sweeps back with the temple.
        def wing_height(t):
            u = clamp((t - .58) / .66)
            root, end = aperture(clamp(t))[1], aperture(1.)[1]
            lift = end + 2.19 + 8.49 * u ** 3.1
            return mix(root + .94, lift, ease((t - .692) / .393))

        def taper(u, v):
            if f:
                t = .58 + u * .66
                root = aperture(clamp(t))[1]
                middle = wing_height(t)
                band = np.maximum(0, np.sin(PI * u)) ** .86 * (4.98 + .53 * blink)
                y, x = middle + band * (v - .55), xAt(t)
                z = mix(dome(clamp(t), root) + 1.77, face(x, y) + .39, ease((t - .9) / .234))
                return P(x, y, np.maximum(face(x, y) + .32, z))
            t = .46 + u * .65
            up = aperture(.46)[1]
            wing = up + u * 2.4 + u ** 4 * 2.8
            width = np.sin(PI * u) ** .97 * (.6 + .82 * u)
            y = wing + mix(-.84, 1.66, v) * width
            x = xAt(t)
            z = np.maximum(face(x, y) + .42, mix(dome(clamp(t), aperture(clamp(t))[1]) + 1.48, face(x, y) + .4, ease((t - .81) / .31)))
            return P(x, y, z)
        sheet.patch('eyes', 'lash' if f else 'eye_ink', 36 if f else 24, 3, taper, reverse=rev, step=(2, 1))

        if f:
            def corner_point(u, v):
                t = .001 + .109 * u
                lo, hi = aperture(t)
                y = mix(lo, hi, .035 + .87 * (1 - u) * v)
                return P(xAt(t), y, dome(t, y) + .65 + .24 * np.sin(PI * v) * np.sin(PI * u))

            def corner_tone(u, v, q):
                return lerp(np.broadcast_to(col('#ba5754'), u.shape + (3,)), col('#ffbdb0'), .16 + .69 * u + .15 * np.sin(v * PI))
            sheet.patch('eyes', 'eye_corner', 18, 6, corner_point, colour=corner_tone, reverse=rev, step=(2, 2))

            def shine_point(u, v):
                t = .201 + .487 * u
                y0 = aperture(t)[0]
                y = y0 + (.25 + v * .32) * np.sin(PI * u)
                return P(xAt(t), y, dome(t, y0) + 1.61)

            def shine_tone(u, v, q):
                return lerp(np.broadcast_to(col('#e6b99e'), u.shape + (3,)), col('#fffcf2'), (.45 + .53 * v) * bell((u - .38) / .41))
            sheet.patch('eyes', 'eye_corner', 29, 4, shine_point, colour=shine_tone, reverse=rev, step=(2, 2))
            for i in range(9):
                t = .493 + .057 * i + .017 * np.sin(2.67 * i)

                def one_lash(u, v, t=t, i=i):
                    a = .078 + .018 * i + .007 * np.cos(2.6 * i)
                    s = t + u * a * (1 - .14 * u)
                    y0, base = aperture(t)[1], wing_height(t) + .39
                    y = base + u * (1.87 + .19 * i) + u * u * (2.09 + .26 * i + .71 * np.sin(2.18 * i)) + (v - .5) * (.71 + .114 * i) * (1 - u) ** 1.34
                    return P(xAt(s), y, dome(t, y0) + 1.81 + 2.81 * u - 1.29 * u * u)
                sheet.patch('eyes', 'lash', 12, 2, one_lash, reverse=rev, step=(2, 1))

        def brow(u, v):
            a = (9.4 if f else 5.6) + (43.3 if f else 51.2) * u
            rise = raise_ * (4.8 + 3.4 * u) + side * (1.15 if f else -.87) * np.sin(u * PI)
            apex = .69 if f else .77
            arch = np.minimum(1, u / apex)
            if f:
                y0 = eyeY + 10.12 + 15.74 * (1 - (1 - arch) ** 1.27) - 5.23 * np.maximum(0, (u - apex) / (1 - apex)) ** 1.34
            else:
                y0 = eyeY + 1.34 + 13.51 * (1 - (1 - arch) ** 1.13) - 4.91 * np.maximum(0, (u - apex) / (1 - apex)) ** 1.36
            width = (5.64 if f else 9.8) * (.95 + .1 * np.sin(PI * u)) * ease(u * 14) * (1 - u ** (2.36 if f else 3.54)) + .08
            y = y0 + rise + (v - .24) * width
            return P(side * a, y, face(side * a, y) + .72 + .35 * np.sin(PI * v))
        # Redline's right brow is split by his scar.
        for a, b in ([(0, .642), (.703, 1)] if not f and side == -1 else [(0, 1)]):
            sheet.patch('eyes', 'brow', 32, 5, lambda u, v, a=a, b=b: brow(mix(a, b, u), v), reverse=rev, step=(2, 1))
        for j in range(13):
            t = .014 + .046 * j

            def hair(u, v, t=t, j=j):
                q = brow(t + u * .084, clamp(u * 1.13 + .012))
                y = q[..., 1] + (v - .5) * .41 * np.sin(PI * u) + (u - .53) * (.94 if j % 2 else 1.77)
                x = q[..., 0] - side * .98 * (1 - u)
                return P(x, y, face(x, y) + .9 + .32 * np.sin(PI * u))
            sheet.patch('eyes', 'eye_ink', 7, 1, hair, reverse=rev, step=(2, 1))

        # The nostril is a broken painted line on the flared wing, not a hole.
        def nostril(u, v):
            x = side * ((5.6 if f else 6.5) + u * (6.8 if f else 9.5))
            y = tip - (5.4 if f else 5) + 1.45 * np.sin(PI * u) + .35 * u + (v - .5) * (1.3 if f else 1.9) * np.sin(PI * u) ** .54
            return P(x, y, face(x, y) + .43)
        sheet.patch('markings', 'fine_line', 21, 3, nostril, reverse=rev, step=(2, 1))
