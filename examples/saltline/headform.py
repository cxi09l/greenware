"""Drawing tools shared by the Saltline heads.

Head space is millimetres around the head bone: +X toward the character's left, +Y up and
+Z toward the face. Sheet.emit() turns it into the figure's design frame (+Z up, front -Y).
Every surface is a regular (u, v) patch evaluated on whole NumPy grids.
"""
import numpy as np

PI, TAU = np.pi, 2 * np.pi


def clamp(t, a=0., b=1.):
    return np.clip(t, a, b)


def ease(t):
    t = np.clip(t, 0., 1.)
    return t * t * (3 - 2 * t)


def bell(t):
    return np.exp(-np.square(t))


def mix(a, b, u):
    return a + (b - a) * u


def P(x, y, z):
    """Stack coordinate grids into (..., 3) points."""
    return np.stack(np.broadcast_arrays(x, y, z), -1).astype(float)


def linear(hex_colour):
    """sRGB '#rrggbb' to a linear RGB array."""
    c = np.array([int(hex_colour[i:i + 2], 16) for i in (1, 3, 5)]) / 255.
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


def lerp(a, b, t):
    """Blend colour arrays (..., 3) by t (...)."""
    t = np.asarray(t, float)[..., None]
    return a + (b - a) * t


def seeded(seed):
    """A small repeatable generator, so every build draws the same freckles and locks."""
    state = [seed & 0xffffffff]

    def rand():
        state[0] = (state[0] * 1664525 + 1013904223) & 0xffffffff
        return state[0] / 4294967296.
    return rand


def section(rows):
    """Shape-preserving Hermite interpolation through rows of (y, value, value, ...)."""
    R = np.array(rows, float)
    last = len(R) - 1
    slopes = np.zeros_like(R)
    for i in range(len(R)):
        p, n = R[max(0, i - 1)], R[min(last, i + 1)]
        for k in range(R.shape[1]):
            a = (R[i, k] - p[k]) / ((R[i, 0] - p[0]) or 1)
            b = (n[k] - R[i, k]) / ((n[0] - R[i, 0]) or 1)
            slopes[i, k] = b if i == 0 else a if i == last else (2 * a * b / (a + b) if a * b > 0 else 0.)

    def at(y):
        y = np.asarray(y, float)
        i = np.clip(np.searchsorted(R[1:, 0], y, side='left'), 0, last - 1)
        a, b = R[i], R[i + 1]
        step = b[..., 0] - a[..., 0]
        t = clamp((y - a[..., 0]) / step)
        out = []
        for k in range(1, R.shape[1]):
            out.append(mix(a[..., k], b[..., k], ease(t))
                       + step * t * (1 - t) * ((1 - t) * slopes[i, k] - t * slopes[i + 1, k]))
        return np.array(out)
    return at


class Curve:
    """Centripetal Catmull-Rom spline through 3D points, with arc-length sampling."""

    def __init__(self, points):
        self.p = np.array(points, float)
        if self.p.shape[1] == 2:
            self.p = np.column_stack([self.p, np.zeros(len(self.p))])
        t = np.linspace(0, 1, 201)
        q = self.point(t)
        d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
        self._t, self._s = t, d / max(d[-1], 1e-9)

    def point(self, t):
        t = np.atleast_1d(np.asarray(t, float))
        p, n = self.p, len(self.p)
        x = (n - 1) * t
        i = np.floor(x).astype(int)
        w = x - i
        end = i >= n - 1
        i = np.where(end, n - 2, i)
        w = np.where(end, 1., w)
        first = 2 * p[0] - p[1]
        tail = 2 * p[-1] - p[-2]
        ext = np.vstack([first, p, tail])
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        dt0 = np.sum((p0 - p1) ** 2, 1) ** .25
        dt1 = np.sum((p1 - p2) ** 2, 1) ** .25
        dt2 = np.sum((p2 - p3) ** 2, 1) ** .25
        dt1 = np.where(dt1 < 1e-4, 1., dt1)
        dt0 = np.where(dt0 < 1e-4, dt1, dt0)
        dt2 = np.where(dt2 < 1e-4, dt1, dt2)
        a, b, c = dt0[:, None], dt1[:, None], dt2[:, None]
        t1 = ((p1 - p0) / a - (p2 - p0) / (a + b) + (p2 - p1) / b) * b
        t2 = ((p2 - p1) / b - (p3 - p1) / (b + c) + (p3 - p2) / c) * b
        c2 = -3 * p1 + 3 * p2 - 2 * t1 - t2
        c3 = 2 * p1 - 2 * p2 + t1 + t2
        w = w[:, None]
        return p1 + t1 * w + c2 * w * w + c3 * w * w * w

    def tangent(self, t):
        t = np.atleast_1d(np.asarray(t, float))
        a, b = np.clip(t - 1e-4, 0, 1), np.clip(t + 1e-4, 0, 1)
        d = self.point(b) - self.point(a)
        return d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-12)

    def to_t(self, u):
        return np.interp(u, self._s, self._t)

    def point_at(self, u):
        return self.point(self.to_t(u))

    def tangent_at(self, u):
        return self.tangent(self.to_t(u))


class Face:
    """The facial planes of one character: a smooth skull section plus local relief."""

    def __init__(self, f):
        self.f = f
        # y, half-width, temple depth, facial plane, back of the head.
        self.rows = [
            [10, .1, 71, 71.1, 70.9], [11, 11, 69, 77, 61], [16, 23, 61, 81, 35], [26, 39, 46, 81, -45],
            [37, 49, 28, 81, -61], [46, 54, 14, 82, -65], [60, 58, 3, 83, -74], [78, 65, -3, 83, -85],
            [91, 67, -7, 85, -91], [105, 67, -8, 84, -94], [123, 68, -8, 88, -96], [145, 70, -9, 87, -95],
            [166, 67, -9, 79, -90], [184, 58, -8, 66, -77], [198, 47, -8, 53, -63], [208, 29, -10, 34, -43],
            [213, 14, -11, 12, -27], [214, .1, -11, -10.9, -11.1]
        ] if f else [
            [-5.2, .1, 84, 84.1, 83.9], [-4.8, 16, 82, 89, 70], [-2.4, 24, 76, 94, 55], [8, 36, 61, 96, 11],
            [18, 50, 39, 92, -55], [27, 57, 18, 89, -67], [42, 60, 7, 90, -71], [60, 64, -2, 89, -79],
            [77, 71, -6, 90, -88], [94, 72, -7, 88, -95], [111, 73, -8, 93, -100], [131, 74, -8, 91, -100],
            [154, 70, -8, 82, -95], [174, 60, -9, 70, -84], [190, 46, -10, 51, -67],
            [201, 27, -11, 26, -45], [205, 13, -12, 5, -27], [206, .1, -12, -11.9, -12.1]
        ]
        self.bottom, self.top = self.rows[0][0], self.rows[-1][0]
        self._raw = section(self.rows)
        self.eyeY, self.tip, self.lipY, self.eyeX = (102, 74, 52, 33) if f else (94, 61, 40, 34)
        # Depth of the nose. A single curve keeps one clean tip in profile.
        self._bridge = section([
            [62, 86], [66, 91], [70, 99], [73, 102], [75, 102], [83, 96], [93, 90],
            [101, 87], [106, 86], [117, 89], [130, 89]
        ] if f else [
            [49, 94], [53, 99], [56, 110], [59, 116], [61, 116], [72, 108], [85, 97],
            [94, 93], [99, 92], [110, 96], [125, 94]
        ])
        self.pigment = linear('#efa27f' if f else '#e19a6f')
        self.red = linear('#da5a5d' if f else '#b0573d')
        self.tan = linear('#a95042' if f else '#883c2c')
        self.grain = np.random.default_rng(871)

    def fit(self, y):
        """Half-width, temple depth, facial plane and back depth at height y."""
        y = np.asarray(y, float)
        a = self._raw(y)
        r = (2.65 if self.f else 1.85) * ease((y - self.bottom) / 9) * ease((self.top - y) / 12)
        soft = .5 * a + .25 * (self._raw(y - r) + self._raw(y + r))
        return np.where(r < .01, a, soft)

    def relief(self, x, y):
        f, a = self.f, np.abs(x)
        eyeY, eyeX, tip, lipY = self.eyeY, self.eyeX, self.tip, self.lipY

        def E(cx, cy, rx, ry):
            return bell((a - cx) / rx) * bell((y - cy) / ry)
        ridgeY = eyeY + 7 + (a - 15) * (.33 if f else .26)
        orbit = -(4.65 if f else 6.4) * E(eyeX, eyeY, 21, 12)
        brow = (2.7 if f else 7.4) * E(27, ridgeY, 24, 10 if f else 8)
        cheek = ((4.85 if f else 5.9) * E(43, eyeY - 17 + .31 * (a - 41), 24 if f else 21, 16 if f else 13)
                 - (.44 if f else 3.35) * E(46, eyeY - 39, 16, 20))
        jaw = (1.15 if f else 5.12) * E(49, 38 if f else 32, 12, 14)
        groove = (.63 if f else 1) * (-.93 * E(0, lipY + 10, 2.7, 6) + .62 * E(3, lipY + 10, 2.4, 6))
        muzzle = (2.85 if f else 4.1) * E(0, lipY, 27, 17) - (.85 if f else 1.65) * E(0, lipY - 11, 16, 5)
        wing = ((5.42 if f else 7.1) * E(10 if f else 12, tip - 3, 5.3, 5.4)
                - (1 if f else 1.7) * E(8 if f else 9, tip - 6, 3, 2.1)
                - (.83 if f else 1.5) * E(15 if f else 17, tip - 4, 2.5, 4.5))
        spread = (7.3 if f else 8.3) + ease((y - tip - 5) / 27) * 4
        mask = ease((y - tip + 14) / 7) * ease((eyeY + 25 - y) / 10)
        nose = mask * (self._bridge(y)[0] - self.fit(y)[2]) * bell(x / spread) + wing
        return orbit + brow + cheek + jaw + groove + muzzle + nose

    def face(self, x, y, ring=None):
        """Depth (+Z) of the front of the head at (x, y)."""
        w, z0, z1 = (self.fit(y) if ring is None else ring)[:3]
        r = clamp(np.abs(x) / w)
        return z0 + (z1 - z0) * np.sqrt(np.maximum(0, 1 - r * r)) * (1 + .17 * r * r) + ease((1 - r) * 6) * self.relief(x, y)

    def colour(self, x, y, frontal):
        f, a = self.f, np.abs(x)
        eyeY, eyeX, tip, lipY = self.eyeY, self.eyeX, self.tip, self.lipY
        m = frontal.astype(float)
        rose = (.39 if f else .2) * bell((a - 43) / 20) * bell((y - eyeY + 15) / 15) + .15 * bell(a / 15) * bell((y - tip) / 14)
        # Broad shade under the brow and the wing of the nose. The bridge and lid margins stay clear.
        shadow = ((.61 if f else .72) * bell((a - eyeX + 4) / 21) * bell((y - eyeY - 6 - .22 * (a - eyeX)) / 10)
                  + (.57 if f else .54) * bell((a - 8) / 7.9) * bell((y - tip + 4.4) / 4.65)
                  + (.21 if f else .14) * bell((a - 13.75) / 7.1) * bell((y - eyeY - 5) / 12.2))
        shade = ((.055 if f else .13) * bell((a - 49) / 12) * bell((y - 48) / 20)
                 + (.55 if f else .08) * bell((a - 1) / 9) * bell((y - lipY + 13.8) / 3.1))
        c = lerp(lerp(np.broadcast_to(self.pigment, a.shape + (3,)), self.red, rose * m), self.tan, clamp((shadow + shade) * m))
        return c * (.987 + .026 * self.grain.random(a.shape))[..., None]

    def head_point(self, u, v):
        """The closed skull, cheeks and jaw as one surface: u around, v from chin to crown."""
        f = self.f
        phi = (u - .5) * TAU
        angle = phi - .45 * np.sin(phi)
        y = mix(self.bottom, self.top, v)
        ring = self.fit(y)
        w, z0, back = ring[0], ring[1], ring[3]
        pole = (v == 0) | (v == 1)
        x = np.where(pole, 0., w * np.sin(angle))
        z = np.where(pole, z0, np.where(np.cos(angle) >= 0, self.face(x, y, ring), z0 + (z0 - back) * np.cos(angle)))
        # A shallow wedge under the jaw rising to both corners of the jaw.
        chin = y - .6 * bell((y - 11) / 13) if f else y
        if f:
            plane = (36 + .112 * np.hypot(x, 11) - .428 * z
                     + (2.8 * bell((z - 18) / 22) - 5.2 * bell((z - 48) / 18)) * bell(x / 39))
        else:
            plane = 32 + .061 * np.hypot(x, 5) - .408 * z - 3.6 * bell((z - 48) / 21) * bell(x / 47)
        gap = plane - chin
        raised = chin + .44 * (gap + np.sqrt(gap * gap + (72 if f else 22))) * ease((z + 21) / 52)
        return P(x, raised, z)


def stride(n, step):
    """Indices 0..n thinned to about one in `step`, always keeping both ends."""
    count = max(1, int(np.ceil(n / step)))
    return np.round(n * np.arange(count + 1) / count).astype(int)


class Sheet:
    """Collects patches into one mesh per (group, material).

    coarsen maps a group to a multiplier of every patch's sampling step: above 1 the same
    surfaces are sampled more sparsely.
    """

    def __init__(self, coarsen=None):
        self.coarsen = coarsen or {}
        self.buckets = {}
        self.tris = {}

    def patch(self, group, material, n, m, point, colour=None, reverse=False, step=(1, 1), us=None):
        coarse = self.coarsen.get(group, 1.)
        cols = np.asarray(us, float) if us is not None else stride(n, step[0] * coarse) / n
        rows = stride(m, step[1] * coarse) / m
        U, V = np.meshgrid(cols, rows)
        q = point(U, V)
        rgb = np.clip(colour(U, V, q), 0., 1.) if colour is not None else np.ones(q.shape)
        w, h = len(cols), len(rows)
        k = np.arange(w * h).reshape(h, w)
        a, b, c, d = k[:-1, :-1].ravel(), k[:-1, 1:].ravel(), k[1:, :-1].ravel(), k[1:, 1:].ravel()
        if reverse:
            faces = np.r_[np.c_[a, c, b], np.c_[b, c, d]]
        else:
            faces = np.r_[np.c_[a, b, c], np.c_[b, d, c]]
        self.add(group, material, q.reshape(-1, 3), faces, rgb.reshape(-1, 3))

    def add(self, group, material, q, faces, rgb):
        # Weld the seams and poles of closed patches, then drop collapsed triangles.
        key = np.round(q * 1e3).astype(np.int64)
        _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
        inverse = inverse.ravel()
        faces = inverse[faces]
        ok = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
        faces = faces[ok]
        q, rgb = q[first], rgb[first]
        t = q[faces]
        area = np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)
        faces = faces[area > 1e-5]
        # A sliver folded back over its neighbours cannot be lit smoothly; leave it out.
        for _ in range(3):
            t = q[faces]
            normal = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            smooth = np.zeros_like(q)
            for k in range(3):
                np.add.at(smooth, faces[:, k], normal)
            unit = normal / np.linalg.norm(normal, axis=1, keepdims=True)
            keep = np.all(np.einsum('ij,ikj->ik', unit, smooth[faces]) > 0, axis=1)
            if keep.all():
                break
            faces = faces[keep]
        if not len(faces):
            return
        used = np.unique(faces)
        remap = np.zeros(len(q), int)
        remap[used] = np.arange(len(used))
        q, rgb, faces = q[used], rgb[used], remap[faces]
        bucket = self.buckets.setdefault((group, material), [[], [], [], 0])
        bucket[0].append(q)
        bucket[1].append(faces + bucket[3])
        bucket[2].append(rgb)
        bucket[3] += len(q)

    def emit(self, part, to_design):
        """Hand each bucket to part(group, material, design_points, faces, colours)."""
        total = 0
        for (group, material), (qs, fs, cs, _) in self.buckets.items():
            q, faces, rgb = np.vstack(qs), np.vstack(fs), np.vstack(cs)
            part(group, material, to_design(q), faces, rgb)
            self.tris[group] = self.tris.get(group, 0) + len(faces)
            total += len(faces)
        return total
