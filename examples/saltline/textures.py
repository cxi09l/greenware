"""Painted cutout sheets for foliage, and a soft disc for contact shade and lamp glow.

Everything is drawn at twice the final size and reduced, which smooths the cut
edges. Clear pixels keep a leaf colour so that mipmaps do not darken the rims.
"""
from functools import lru_cache
from io import BytesIO
from math import cos, pi, sin

import numpy as np
from PIL import Image, ImageDraw

SIZE = 512
BIG = SIZE*2


def _canvas(under):
    img = Image.new("RGBA", (BIG, BIG), (*under, 0))
    return img, ImageDraw.Draw(img)


def _pick(rng, colours):
    base = np.array(colours[int(rng.integers(len(colours)))], float)
    return tuple(int(v) for v in np.clip(base*rng.uniform(.9, 1.1), 0, 255))+(255,)


def _done(img):
    return img.resize((SIZE, SIZE), Image.LANCZOS)


def _needle(draw, x, y, angle, length, width, colour):
    dx, dy = cos(angle), sin(angle)
    tip = (x+dx*length, y+dy*length)
    draw.polygon([(x-dy*width, y+dx*width), (x+dy*width, y-dx*width), tip], fill=colour)


def needles():
    rng = np.random.default_rng(41)
    img, draw = _canvas((96, 118, 48))
    hub = (512, 800)
    deep = ((30, 52, 36), (42, 62, 40), (55, 80, 42), (70, 98, 44))
    bright = ((160, 176, 40), (204, 204, 54), (236, 216, 58), (122, 152, 50))
    tufts = [(512, 250, 1.05), (300, 330, .95), (735, 320, .95), (170, 520, .9), (862, 505, .9),
             (400, 520, 1.), (640, 510, 1.), (270, 700, .8), (760, 705, .8), (512, 660, .9)]
    for x, y, s in tufts:
        mx, my = (x+hub[0])/2+rng.uniform(-30, 30), (y+hub[1])/2-40
        draw.line([hub, (mx, my), (x, y)], fill=(78, 52, 40, 255), width=17, joint="curve")
    # Each bud throws thin needles all round, shaded ones first, so the edge stays feathered.
    for colours, count, reach, width in ((deep, 66, 196, 4.6), (bright, 46, 182, 3.6)):
        for x, y, s in tufts:
            lean = np.arctan2(y-hub[1], x-hub[0])*.45+(-pi/2)*.55
            for k in range(count):
                a = lean+(rng.uniform(-pi, pi) if k % 3 == 0 else rng.normal(0, .9))
                start = rng.uniform(.0, .16)*reach*s
                _needle(draw, x+cos(a)*start, y+sin(a)*start, a+rng.uniform(-.06, .06),
                        rng.uniform(.55, 1.)*reach*s, width, _pick(rng, colours))
    return _done(img)


def _leaf(draw, x, y, angle, length, width, colour, rib=None, shadow=.68):
    dx, dy = cos(angle), sin(angle)
    def at(u, v):
        return (x+dx*u*length-dy*v*width, y+dy*u*length+dx*v*width)
    upper = [at(0, 0), at(.2, .34), at(.45, .48), at(.72, .34), at(1, 0)]
    lower = [at(.72, -.36), at(.45, -.5), at(.2, -.36)]
    draw.polygon(upper+lower, fill=colour)
    dark = tuple(int(c*shadow) for c in colour[:3])+(255,)
    draw.polygon(upper+[at(.6, 0), at(.3, 0)], fill=dark)
    if rib:
        draw.line([at(.04, 0), at(.86, 0)], fill=rib, width=5)


def _foliage(seed, flowering):
    rng = np.random.default_rng(seed)
    img, draw = _canvas((190, 50, 110) if flowering else (112, 140, 44))
    greens = ((62, 96, 40), (104, 138, 36), (150, 172, 40), (186, 186, 58), (80, 116, 48))
    root = (512, 540)
    ends = []
    for k in range(22):
        a = k*2.39996+rng.uniform(-.3, .3)
        r = rng.uniform(170, 390)
        end = (512+cos(a)*r, 512+sin(a)*r*.92)
        ends.append(end)
        bend = ((root[0]+end[0])/2+rng.uniform(-60, 60), (root[1]+end[1])/2+rng.uniform(-60, 60))
        draw.line([root, bend, end], fill=(72, 74, 36, 255), width=9, joint="curve")
        heading = np.arctan2(end[1]-bend[1], end[0]-bend[0])
        for i in range(7):
            t = .25+i*.125
            px, py = bend[0]*(1-t)+end[0]*t, bend[1]*(1-t)+end[1]*t
            side = 1 if i % 2 else -1
            _leaf(draw, px, py, heading+side*rng.uniform(.55, 1.25), rng.uniform(72, 118), rng.uniform(52, 76),
                  _pick(rng, greens), rib=(196, 205, 100, 255))
    if flowering:
        pinks = ((250, 40, 120), (242, 24, 84), (255, 82, 150), (228, 34, 138), (255, 138, 184))
        heads = [e for e in ends]+[(512+rng.uniform(-230, 230), 512+rng.uniform(-230, 230)) for _ in range(17)]
        for x, y in heads:
            for _ in range(int(rng.integers(3, 6))):
                cx, cy = x+rng.uniform(-48, 48), y+rng.uniform(-48, 48)
                first = rng.uniform(0, 2*pi)
                colour = _pick(rng, pinks)
                for p in range(3):
                    _leaf(draw, cx, cy, first+p*2*pi/3, rng.uniform(50, 72), rng.uniform(54, 76), colour,
                          rib=(255, 160, 190, 255), shadow=.82)
                draw.ellipse([cx-7, cy-7, cx+7, cy+7], fill=(255, 236, 196, 255))
    return _done(img)


def vines():
    return _foliage(77, False)


def bloom():
    return _foliage(78, True)


def _soft(solid, edge):
    img = np.zeros((128, 128, 4), np.uint8)
    y, x = np.mgrid[0:128, 0:128]
    r = np.hypot(x-63.5, y-63.5)/64.
    fade = np.clip((1-r)/(1-solid), 0, 1)
    img[..., :3] = 255
    img[..., 3] = (255*fade**edge).astype(np.uint8)
    return Image.fromarray(img, "RGBA")


# Sheet edge in texels. Needles keep more: they are seen closest.
EDGE = {"needles": 512, "vines": 256, "bloom": 256}


@lru_cache(maxsize=None)
def image(name):
    """The sheet as a palette PNG's image, small enough to repeat in every asset that uses it."""
    if name == "shade":
        return _soft(.45, 1.3)
    if name == "halo":
        return _soft(.02, 2.0)
    full = {"needles": needles, "vines": vines, "bloom": bloom}[name]()
    small = full.resize((EDGE[name], EDGE[name]), Image.LANCZOS)
    return small.quantize(96, method=Image.FASTOCTREE, dither=Image.NONE)


@lru_cache(maxsize=None)
def png(name):
    out = BytesIO()
    image(name).save(out, "PNG", optimize=True)
    return out.getvalue()


@lru_cache(maxsize=None)
def outline(name):
    """An octagon, in card coordinates from -1 to 1, that holds every visible texel.

    Trimming cards to it saves the pixels that would only be cut away.
    """
    alpha = np.asarray(image(name).convert("RGBA"))[..., 3]
    rows, cols = np.nonzero(alpha > 60)
    u = (cols+.5)/alpha.shape[1]*2-1
    v = 1-(rows+.5)/alpha.shape[0]*2
    angle = np.arange(8)*np.pi/4
    normals = np.stack([np.cos(angle), np.sin(angle)], axis=1)
    reach = (np.stack([u, v], axis=1) @ normals.T).max(0)
    corners = []
    for i in range(8):
        a = np.array([normals[i], normals[(i+1) % 8]])
        corners.append(np.linalg.solve(a, reach[[i, (i+1) % 8]]))
    return np.clip(np.array(corners), -1, 1)
