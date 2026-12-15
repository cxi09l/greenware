"""The far rim of the tarn. Two folds of granite below a hand-coloured dawn sky."""
from math import cos, sin, pi
import numpy as np
from greenware import Asset, geom, mesh, drop

A, B = -.79, 3.78


def tone(hex_code):
    return np.array(geom.srgb_hex(hex_code)[:3])


def clouds():
    # The cove carries the colours of the sky even in a neutral review light.
    y, x = np.mgrid[0:576, 0:2048].astype(np.float32)
    a = A + x*(B-A)/2047.
    z = -1.6 + y*22./575
    q = (a-.594)*31.
    r = np.hypot(q, z-7.46)
    palette = np.array([[240, 187, 166], [255, 215, 179], [255, 187, 148],
                        [217, 174, 173], [144, 171, 198], [73, 140, 187]])
    rgb = np.stack([np.interp(z, [-1.6, 4., 7., 8.6, 12., 20.4], col)
                    for col in palette.T], axis=2)
    strata = z + .24*np.sin(6*a) + .10*np.sin(18*a+z) + .08*np.cos(27*a-4*z)
    fibres = (np.sin(5*strata-.66*a) + .6*np.cos(13*z+37*a)
              + .38*np.sin(36*z-51*a) + .33*np.sin(78*z+78*a))
    veils = np.clip((np.sin(1.85*strata+4*a) + .61*np.cos(9*a+z*.8) +
                    .34*fibres - .77)*1.57, 0., 1.)
    rgb += veils[...,None]*np.array([38., 23., 10.])
    rgb += np.exp(-.019*r*r)[...,None]*np.array([38., 33., 28.])
    rgb += np.exp(-.56*r*r)[...,None]*np.array([35., 32., 26.])
    rgb[r < .531] = [255., 255., 238.]
    return np.clip(rgb, 0, 255).astype('uint8')


def cove(a):
    a.material("daybreak", base_color="#FFFFFF", base_map=clouds(),
               glow="#ECA38C", glow_strength=.25, roughness=1.)
    points, faces, uv = [], [], []
    for j, theta in enumerate(np.linspace(A, B, 105)):
        for z in [-1.6, 20.4]:
            points.append([31*cos(theta), 31*sin(theta), z])
            uv.append([j/104, (z+1.60)/22.])
        if j:
            n = j*2
            faces.extend([(n-2, n-1, n), (n, n-1, n+1)])
    a.part(mesh(points, faces, uv0=uv), group="sky", material="daybreak")


def ridgeline(a, rng, far):
    points, colors, faces = [], [], []
    t = np.linspace(A, B, 293)
    gradient = [tone(c) for c in (("#EACAC2", "#A9A8BF", "#FFCC9B", "#FFEAD3") if far else
                                 ("#AAC7C3", "#496E81", "#9E99AD", "#DAA986"))]
    cols = 6
    for j, angle in enumerate(t):
        def cone(mid, reach):
            return max(0., 1.-abs(angle-mid)/reach)
        h = 4.3 + .78*sin(5.1*angle) + .33*cos(19*angle)
        h += (6.9*cone(1.015,.396) + 1.9*cone(1.18,.18) + 3.0*cone(.09, .37)
              + 2.4*cone(.319,.211) + 4.9*cone(1.91,.52) + 3.21*cone(2.40,.38))
        h -= .85*cone(.587,.26)
        h += .52*sin(45*angle) + .26*cos(97*angle) + rng.uniform(-.31, .31)
        if not far:
            h = (2.8 + 1.2*cos(5*angle+.1) + .36*sin(16*angle) + .23*sin(39*angle)
                 + 2.08*cone(1.17,.59) + 1.28*cone(2.37,.47) + rng.uniform(-.23,.23))
        # Vary depth at every spur so the folds have real parallax.
        radial = (.64*cos(angle*35)+.91*sin(angle*13)+rng.uniform(-.37,.37))
        for k, f in enumerate([0., .23, .48, .71, .89, 1.]):
            if far:
                r = 16.0 + 9.*f + radial*f
                z = -1.4 + (h+1.4)*f
            else:
                r = 12.45 + 6.*f + radial*f
                z = -1.5 + (h+1.5)*f
            if 0 < k < 5:
                z += rng.uniform(-.20, .20)
            points.append([r*cos(angle), r*sin(angle), z])
            mix = min(1., max(0., (z-.65)/3.35))
            shade = (1.-mix)*gradient[0] + mix*gradient[1]
            sun = np.clip((z-(5.55 if far else 3.97)+.72*sin(41*angle))*.48, 0., 1.)
            snow = np.clip((z+sin(73*angle)-6.2)*.86, 0., 1.) if far else 0.
            tint = gradient[2]*(1.-snow)+gradient[3]*snow
            shade = shade*(1.-sun)+sun*tint
            colors.append(np.clip(shade*rng.uniform(.83, 1.05), 0, 1))
            if j and k:
                n = len(points)-1
                faces.extend([(n-cols-1, n-cols, n), (n-cols-1, n, n-1)])
    a.part(mesh(points, faces, colors=colors, crease_deg=27),
           group="alpenglow" if far else "foothills", material="haze" if far else "blue_shale")
    return np.array(points).reshape(-1, cols, 3)


def fringe(a, rng, ridge):
    # Small, distant spruces trace the lower skyline. Use occasional gaps between groves.
    a.material("spruce", base_color="#FFFFFF", roughness=1., double_sided=True,
               glow="#578394", glow_strength=.19)
    for col in (3, 5):
        for j in range(5, len(ridge)-1, 2):
            if rng.random() < .25:
                continue
            pos = ridge[j, col]
            h = rng.uniform(.38, 1.48)
            shade = tone(rng.choice(["#316178", "#396878", "#57868E", "#548190"]))
            verts, cols, faces = [], [], []
            for k in range(4):
                level = -.36 + k*.237
                radius = .217-.037*k
                side = np.array([-pos[1],pos[0],0.])
                side = side/np.linalg.norm(side) * h*radius
                base = pos + [0., 0., h*level]
                verts += [base-side, base+side, base+[.03,0.,h*(.622-.066*k)]]
                cols += [shade*.82, shade, shade*1.19]
                faces.append([k*3, k*3+1, k*3+2])
            a.part(mesh(verts, faces, colors=cols, two_sided=True),
                   group="firs" if col == 5 else "fir_detail", material="spruce")


def build(p):
    a = Asset("cirque")
    rng = np.random.default_rng(830)
    cove(a)
    a.material("haze", base_color="#FFFFFF", glow="#D7A49F", glow_strength=.28, roughness=.93)
    a.material("blue_shale", base_color="#FFFFFF", glow="#7B95AB", glow_strength=.14, roughness=.89)
    ridgeline(a, rng, True)
    ridge = ridgeline(a, rng, False)
    fringe(a, rng, ridge)
    a.levels(2, fir_detail=drop(1))
    return a
