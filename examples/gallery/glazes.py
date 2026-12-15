"""Procedural marble, limestone, patinated copper and weathered terrace paving.

The mineral field is periodic in both directions. The same field establishes
colour, grain scale, roughness and the delicate relief of each vein.
"""
from functools import lru_cache
from math import pi

import numpy as np

from tides import SWATCH


def lattice(n):
    axis = (np.arange(n, dtype="f4")+.5)/n
    return np.meshgrid(axis, axis)


def noise(u, v, periods, seed):
    rng = np.random.default_rng(seed)
    source = rng.standard_normal((periods, periods), dtype="f4")
    a, b = (u*periods) % periods, (v*periods) % periods
    i, j = a.astype("i4") % periods, b.astype("i4") % periods
    i1, j1 = (i+1) % periods, (j+1) % periods
    x, y = a - np.floor(a), b - np.floor(b)
    x, y = x*x*(3-2*x), y*y*(3-2*y)
    lo = source[j, i]*(1-x) + source[j, i1]*x
    hi = source[j1, i]*(1-x) + source[j1, i1]*x
    return lo*(1-y) + hi*y


def bytes8(a):
    return np.rint(a).clip(0, 255).astype("u1")


def normal_map(height):
    x = np.roll(height, 1, axis=1) - np.roll(height, -1, axis=1)
    y = np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)
    length = 127. / np.sqrt(1 + x*x + y*y)
    return bytes8(128 + np.stack((x*length, y*length, length), axis=-1))


def textured(colour, roughness, metal, height=None, ao=1.):
    shape = colour.shape[:2]
    orm = np.empty(colour.shape, dtype="u1")
    for k, value in enumerate((ao, roughness, metal)):
        orm[..., k] = bytes8(255*np.broadcast_to(value, shape))
    maps = dict(base_color="#FFFFFF", metallic=1., roughness=1.,
                base_map=bytes8(colour), mr_map=orm)
    if height is not None:
        maps["normal_map"] = normal_map(height)
    if np.ndim(ao):
        maps.update(occlusion_map=orm, occlusion_strength=.65)
    return maps


def rgb(code):
    return np.array(list(bytes.fromhex(code[1:])), dtype="f4")


def sculpture(role, n=640):
    """Warm marble and cast bronze, 1.72 m per repeat on the guardians.

    Shared mineral deposits affect several channels together. The leading
    edges and deep crevices are treated separately by the sculptor's colours.
    """
    u, v = lattice(n)
    seed = 1139 if role == "statuary_marble" else 2231
    rng = np.random.default_rng(seed)
    low = noise(u, v, 3, seed+1)
    mids = noise(u, v, 9, seed+2)
    cloud = noise(u, v, 17, seed+3)
    chips = noise(u, v, 61, seed+4)
    coarse = noise(u, v, 173, seed+5)
    grit = rng.standard_normal(u.shape, dtype="f4")
    if role == "statuary_marble":
        # Fractures on the edges of a folded bed. Each step introduces
        # finer changes in direction, then individual veins die out.
        fold = u+2*v + .168*low + .068*mids + .019*cloud + .0063*chips+.0023*coarse
        ridge = np.abs(np.sin(pi*fold))
        slate = np.clip(.41+.36*mids-.24*chips, .03, 1.)
        warm = np.clip(.58-.29*mids+.22*coarse, 0., 1.)
        hair = np.exp(-ridge*34)*slate
        smoke = np.exp(-ridge*4.8)*slate
        secondary = np.exp(-np.abs(np.sin(pi*(3*fold-u+.052*cloud)))*57)*warm
        fossils = np.maximum(0., .9*coarse+.64*grit-2.04)
        base = rgb("#EDDFC9") + (.025*low+.016*mids+.013*cloud)[..., None]*rgb("#888784")
        base += (.012*coarse+.009*grit)[..., None]*rgb("#D2D5DA")
        base -= (.73*hair+.51*smoke)[..., None]*rgb("#494037")
        base -= (.68*secondary+.26*fossils)[..., None]*rgb("#283038")
        gloss = .366+.026*mids+.018*chips+.013*grit+.065*hair+.055*fossils
        relief = .004*chips+.0061*coarse+.0042*grit-.013*hair-.029*fossils
        return textured(base, gloss, 0., relief)
    # Bright high tin alloy under a translucent brown film. Verdigris
    # follows disconnected islands at the boundaries of the casting skin.
    skin = .61*low-.54*mids+.64*cloud+.29*chips+.21*coarse
    stain = np.clip((skin-.61)*1.4, 0., 1.)
    oxide = .76*np.clip((skin+.138*grit-1.48)*1.3, 0., 1.)
    pit = np.clip((coarse+.6*grit+.4*chips-2.2)*.87, 0., 1.)
    stroke = noise((5*u+.031*cloud)%1., (v+.019*chips)%1., 44, seed+6)
    scratch = np.clip((stroke-1.20)*.64, 0., 1.)
    weight = 1. + .038*low+.043*cloud+.029*chips+.017*grit-.167*stain
    base = rgb("#B47F47") * weight[..., None]
    base += (.093*scratch-.155*pit)[..., None]*rgb("#D8A266")
    base += oxide[..., None]*(rgb("#627169")-base)
    gloss = .312+.038*low+.036*chips+.015*grit+.09*stain+.21*oxide+.06*pit-.044*scratch
    relief = .007*chips+.011*coarse+.006*grit-.042*pit+.027*oxide-.013*scratch
    return textured(base, gloss, .924-.39*oxide-.088*pit, relief)


def mineral(role, n):
    u, v = lattice(n)
    seed = sum(map(ord, role))
    broad = noise(u, v, 4, seed+1)
    middle = noise(u, v, 9, seed+2)
    small = noise(u, v, 23, seed+3)
    grit = noise(u, v, 73, seed+4)
    fine = np.random.default_rng(seed).standard_normal(u.shape, dtype="f4")
    wave = 2*pi*(3*u+2*v+.211*broad+.083*middle+.033*small+.018*grit)
    vein = np.exp(-np.abs(np.sin(wave))*(17+1.4*middle))
    hair = np.exp(-np.abs(np.sin(.5*wave+5*pi*u+.173*grit))*12)
    shade, rough, metal = SWATCH[role]
    colour = rgb(shade)[None, None, :]
    if role in {"carrara", "verde", "lapis"}:
        vein_tone = (1.02 + .017*middle + .011*grit + .007*fine +
                     broad*(.023 if role=="carrara" else .081))
        tint = {"carrara": (-33,-35,-29), "verde": (43, 46, 27), "lapis": (34, 25, 18)}[role]
        body = vein_tone[..., None]*colour + (.63*vein+.24*hair)[..., None]*np.array(tint)
        return textured(body, rough+.026*middle+.015*grit+.033*vein, metal,
                        .0048*grit+.006*fine-.021*vein)
    if role in {"limestone", "basalt"}:
        fossils = np.maximum(0., -1.64-fine)
        cast = 1.018 + .032*broad + .012*middle + .018*small+.013*grit+.011*fine-.12*fossils
        return textured(colour*cast[..., None], rough+.024*small+.036*grit, metal,
                        .024*grit+.013*fine-.068*fossils)
    if role == "patina":
        flow = noise(4*u+.071*middle, v+.028*small, 12, seed+51)
        green = np.clip(.52+.118*broad+.083*middle+.072*small+.055*grit+.05*flow, 0., 1.)
        base = rgb("#374842") + green[..., None]*(rgb("#629B8A")-rgb("#374842"))
        return textured(base*(1+.022*fine[..., None]), .34+.25*green, .67-.32*green,
                        .007*small+.014*grit+.007*fine)
    # Light follows the burnisher's direction. Patination in pinholes remains
    # matte even where the surrounding leaf has been polished to a high gloss.
    line = noise(2*u+.031*small, v+.003*middle, 53, seed+72)
    pore = np.clip((.57*small+.55*grit+.31*broad+.39*fine-1.28)*.86, 0, 1.)
    grain = .011*small+.014*grit+.014*fine+.013*line
    base = colour*(.987+grain-.233*pore)[..., None]
    return textured(base, rough+.032*small+.017*fine+.022*line+.18*pore,
                    metal-.12*pore, .008*line+.004*fine-.037*pore)


def engraved_tablet():
    """A brass plate chemically blackened, then cut back to a bright line.

    Wrap eight impressions around the tide clock. Two stylised tides and the
    curving fine register are engraved into the plate below the raised work.
    """
    u, v = np.meshgrid((np.arange(768, dtype="f4")+.5)/768,
                       (np.arange(320, dtype="f4")+.5)/320)
    x, z = (u-.5)*2.155, (.5-v)*.92
    a, h = np.abs(x), np.abs(z)
    age = noise(u,v,5,8661)
    cast = noise(u,v,17,873)
    grit = np.random.default_rng(705).standard_normal(u.shape, dtype="f4")
    tarnish = np.clip(.377+.164*age+.113*cast+.086*grit, 0., 1.)
    # Double ruled margin and a band of small alternating pellets.
    inset = np.minimum(1.078-a,.46-h)
    cuts = np.minimum(np.abs(inset-.018)-.0028, np.abs(inset-.062)-.0034)
    dot = np.hypot((x+.022)%.044-.022, h-.419)-.0055
    cuts = np.minimum(cuts, np.where(a<1.032,dot,1.))
    radius = np.hypot(a-.667, z-.04)
    theta = np.arctan2(z-.04, a-.667)
    shell = np.minimum(np.abs(radius-.311)-.0032, np.abs(radius-.286)-.0017)
    shell = np.minimum(shell, np.maximum(np.abs(np.sin(21*theta))*.242-.002,
                                        np.abs(radius-.299)-.008))
    # A fine guilloché appears in the clear ground between raised scrolls.
    waves = np.full_like(x, 1.)
    for i in range(5):
        path = z+.349-i*.025 + (.022+.008*i)*np.cos(4*pi*x+.43*i)
        waves = np.minimum(waves, abs(path)-.0027)
    rays = np.maximum(abs(np.sin(12*np.arctan2(x,z-.037)))*.28-.0031,
                      abs(np.hypot(x,z-.037)-.292)-.056)
    art = np.minimum.reduce([waves, shell, rays])
    cuts = np.minimum(cuts, np.maximum(.069-inset, art))
    brass = np.clip(.54-cuts/.0032,0.,1.)
    groove = np.exp(-abs(cuts)*231)
    base = rgb("#0E1A1F") + tarnish[..., None]*rgb("#254037")
    shine = rgb("#EAB553") * (1+.043*grit-.13*tarnish)[...,None]
    base += brass[...,None]*(shine-base)
    base *= (1-.39*np.exp(-np.maximum(inset,0.)*22)+.025*grit)[...,None]
    return textured(base, .371+.087*tarnish-.197*brass+.013*grit,
                    .42+.53*brass, .009*grit-.178*brass-.063*groove, 1.-.128*groove)


def guardian_field():
    """Incised lapis backing for the wave and shell reliefs on the guardian mounts."""
    u, v = np.meshgrid((np.arange(768, dtype="f4")+.5)/768,
                       (np.arange(160, dtype="f4")+.5)/160)
    x, y = 4.8*(u-.5), .5-v
    a, b = np.abs(x), np.abs(y)
    vein = noise(u, v, 8, 181)+.25*noise(u,v,34,297)
    grit = np.random.default_rng(6438).standard_normal(u.shape, dtype="f4")
    edge = np.minimum(2.4-a, .5-b)
    rim = np.minimum(abs(edge-.033)-.004, abs(edge-.088)-.006)
    seed = np.hypot((x+.05)%.1-.05, b-.441)-.009
    # Radiating channels scooped out for the gilt shell, with two rows of surf.
    radius = np.hypot(x,y+.245)
    rays = np.maximum(abs(np.sin(17*np.arctan2(x,y+.245)))*.44-.005, abs(radius-.574)-.048)
    rays = np.maximum(rays,.175-y)
    needle = np.full_like(x,1.)
    for i in range(4):
        z = -.317+.043*i+(.044+.009*i)*np.cos(4.4*pi*x+.418*i)
        needle = np.minimum(needle,abs(y-z)-.005)
    line = np.minimum(rim, np.minimum(seed, np.maximum(.11-edge, np.minimum(rays, needle))))
    brass = np.clip(.5-line/.009,0.,1.)
    cut = np.exp(-143.*abs(line))
    blue = rgb("#192E45") + (.033*grit+.063*vein)[...,None]*rgb("#837C6E")
    base = blue + brass[...,None]*(rgb("#C59B58")-blue)
    base *= (1-.42*np.exp(-edge*15)+.027*grit)[...,None]
    return textured(base, .277+.016*grit+.021*vein, .11+.82*brass,
                    .008*grit-.14*brass-.043*cut, 1.-.103*cut)


def paving(inside=True):
    u, v = lattice(768 if inside else 512)
    a, b = u+v, v-u
    low = noise(u, v, 7, 352)
    grain = noise(u, v, 30, 288)
    dust = noise(u, v, 195, 52)
    if not inside:
        h = 6*v
        w = 3*u+.5*(np.floor(h)%2)
        grout = np.minimum(np.abs(w-np.round(w)), np.abs(h-np.round(h)))<.016
        tint = .037*np.sin(63.2*np.floor(w)+22.81*np.floor(h))
        freckles = np.maximum(0., -1.24-dust)
        weight = 1+tint+.044*low+.025*grain+.018*dust-.217*grout-.116*freckles
        return textured(weight[..., None]*rgb("#C4B598"), .613+.053*dust, .01,
                        .061*dust-.157*grout-.073*freckles, 1.-.161*grout)
    # Bookmatched diagonal diamonds. At each intersection a tiny brass key
    # replaces the four vulnerable stone corners.
    a *= 2
    b *= 2
    da, db = np.abs(a-np.round(a)), np.abs(b-np.round(b))
    d = np.minimum(da, db)
    ix, iy = np.floor(a), np.floor(b)
    side = (ix+iy)%2
    fold = u+2*v+.101*low+.031*grain+.0027*dust
    phase = pi*(3*fold+u+v)
    vein = np.exp(-14*np.abs(np.sin(phase))) * np.clip(.54+.36*low, .06, 1.)
    filament = np.exp(-22*np.abs(np.sin(phase*2+pi*u+.052*grain)))
    dark = side==1
    white = rgb("#E4D6BD")*(1-(.17*vein+.044*filament)[..., None])
    ink = rgb("#273137")+(49*vein+12*filament)[..., None]
    paint = np.where(dark[..., None], ink, white)
    paint[d<.048] = rgb("#B8A079")
    paint[d<.029] = rgb("#252831")
    paint[da+db<.175] = rgb("#132A30")
    key = da+db<.127
    paint[key] = rgb("#D5A24D")
    paint *= (1+.027*low+.021*grain+.021*dust)[..., None]
    joint = d<.009
    return textured(paint, .218+.019*low+.011*dust+.121*joint-.021*dark,
                    .022+.697*key, .007*dust-.077*joint-.013*vein, 1-.133*joint)


@lru_cache(maxsize=None)
def glaze(role, textures=True):
    """One deterministic recipe per material role, shared by every occurrence."""
    if role in {"statuary_marble", "statuary_bronze"}:
        return sculpture(role)
    if role == "tablet":
        return engraved_tablet()
    if role == "guardian_field":
        return guardian_field()
    if role == "ivory":
        return dict(base_color="#E7D0A9", roughness=.34, metallic=.24)
    if role=="opal":
        return dict(base_color="#F6D492", roughness=.295, metallic=.11,
                    glow="#FFAC4A", glow_strength=1.66)
    if role=="teak":
        u, v = lattice(128)
        grain = .036*noise(u, v, 14, 856) + .069*np.sin(2*pi*(v*33+noise(u,v,4,267)*.223))
        return textured((1+grain)[...,None]*rgb("#9A5632"), .341+grain, 0.)
    if role=="fresco" or role.startswith("painting"):
        from oils import painting
        return dict(base_map=painting(role), base_color="#FFFFFF", roughness=.64 if role=="fresco" else .46)
    if role in {"mosaic", "tideglass"}:
        from chart import mosaic, frieze
        return mosaic() if role=="mosaic" else frieze()
    if role in ("paving", "flags"):
        return paving(role=="paving")
    if not textures:
        color, rough, metal = SWATCH[role]
        return dict(base_color=color, roughness=rough, metallic=metal)
    return mineral(role, 160 if role in {"verde", "carrara", "limestone", "patina"} else 128)
