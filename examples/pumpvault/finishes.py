"""Wet brickwork, wrought and cast metal, and damp cut stone. One UV tile is 3 m."""
from functools import lru_cache

import numpy as np


def noise(u, v, a, b, seed):
    """Two-dimensional periodic value noise with independent horizontal and vertical spans."""
    source = np.random.default_rng(seed).standard_normal((b, a), dtype="f4")
    x, y = u*a, v*b
    i, j = np.floor(x).astype(int)%a, np.floor(y).astype(int)%b
    k, t = (i+1)%a, (j+1)%b
    x, y = x-np.floor(x), y-np.floor(y)
    x, y = x*x*(3-2*x), y*y*(3-2*y)
    low = source[j, i]*(1-x)+source[j, k]*x
    high = source[t, i]*(1-x)+source[t, k]*x
    return low*(1-y)+high*y


def saturate(value):
    return np.clip(value, 0, 1)


def bytes8(value):
    return np.rint(value).clip(0, 255).astype("u1")


def maps(colour, roughness, metal, height, ao):
    # In a tangent-space normal the second channel rises opposite image Y.
    dx = np.roll(height, 1, axis=1)-np.roll(height, -1, axis=1)
    dy = np.roll(height, -1, axis=0)-np.roll(height, 1, axis=0)
    scale = 127./np.sqrt(1+dx*dx+dy*dy)
    normal = bytes8(128 + np.stack((scale*dx, scale*dy, scale), axis=-1))
    orm = bytes8(255*np.stack(np.broadcast_arrays(ao, roughness, metal), axis=-1))
    return dict(base_color="#FFFFFF", metallic=1., roughness=1., base_map=bytes8(colour),
                normal_map=normal, mr_map=orm, occlusion_map=orm, occlusion_strength=.72)


@lru_cache(None)
def coating(role):
    if role == "flame":
        return dict(base_color="#F59B49", glow=(1., .354, .082), glow_strength=3.92,
                    metallic=.03, roughness=.249)

    size = dict(brick=544, metal=256, rock=384)[role]
    axis = (np.arange(size, dtype="f4")+.5)/size
    u, v = np.meshgrid(axis, axis)
    rng = np.random.default_rng(411)
    field = noise(u, v, 4, 4, 34)
    cloud = noise(u, v, 8, 8, 219)
    scale = noise(u, v, 33, 38, 547)
    sand = noise(u, v, 119, 119, 319)
    grit = rng.standard_normal(u.shape, dtype="f4")
    grain = .39*sand+.32*grit
    wash = noise((u+.006*cloud+.001*sand)%1., v, 47, 4, 887)
    damp = saturate(.63+.42*field+.34*cloud+.123*scale+.092*sand)
    salt = saturate(.81*scale+.57*cloud+.45*wash+.41*grain-1.42)
    pores = saturate(1.24*grain+.53*scale-1.36)

    if role == "metal":
        # Warm worn-through edges interrupt a cooler rolled finish.
        score = noise(u, v+.002*cloud, 19, 128, 33)
        rust = saturate((.77*cloud+.38*field+.89*grain+.7*scale-1.38)*1.48)
        scuff = saturate(.67*score+.46*sand+.49*grit-1.21)
        base = 1+.047*cloud+.041*scale+.065*grain-.122*wash-.07*field
        colour = base[..., None]*(205., 207., 205.)
        colour += rust[..., None]*(-55., -121., -151.) + scuff[..., None]*(28., 19., 15.)
        roughness = .396+.04*field+.033*grain+.048*cloud+.306*rust-.076*scuff-.074*damp
        height = .021*score+.027*grain-.168*rust-.131*pores+.05*scuff
        return maps(colour, roughness, .861-.63*rust, height, 1-.27*rust-.221*pores)

    if role == "rock":
        p = u+.61*np.sin(2*np.pi*v)+.119*field+.044*cloud+.024*scale
        line = np.exp(-21*abs(np.sin(2*np.pi*(p+.109*grain))))
        nick = saturate(.51*sand+.81*grit+.38*field-1.13)
        tone = 1+.081*field+.072*cloud+.077*scale+.103*grain-.147*nick+.11*line
        colour = tone[..., None]*(154., 151., 143.)
        colour -= damp[..., None]*(33., 27., 21.)
        colour += salt[..., None]*(33., 36., 35.)
        roughness = .665-.392*damp+.05*grain+.077*salt+.093*nick
        height = .23*field+.146*cloud+.117*scale+.073*grain-.144*pores-.097*nick-.014*line
        return maps(colour, roughness, .026, height*(1-.46*damp), 1-.36*pores-.16*nick)

    # Header and stretcher courses in a running bond. Disturb the sides and
    # bed joints once so lime, bevels and damp all follow the same broken line.
    x = (u+.00146*scale+.00068*sand+.00039*grain)*9
    y = (v+.00173*cloud+.00087*scale+.00061*grain)*22
    row = np.floor(y).astype(int)
    x += .5*(row%2)
    col = np.floor(x).astype(int)
    chips = saturate(.73*scale+.39*sand+.65*grain-1.31)
    distance = np.minimum((.5-abs(x%1-.5))/9, (.5-abs(y%1-.5))/22)
    mortar = saturate((.0038-distance)*548+chips)
    shoulder = saturate((distance-.00125-.0018*chips)/.0044)
    edge = shoulder*shoulder*(3-2*shoulder)
    kiln = rng.standard_normal((22, 9), dtype="f4")[row%22, col%9]
    clinker = saturate((.331*field-.45*cloud+.539*kiln-.43)*1.57)
    bath = saturate(.53*wash+.542*field+.39*scale+.25*grain-.43)
    tone = 1 + .096*field + .082*cloud + .084*kiln + .072*scale + .16*grain
    brick = tone[..., None]*(158., 84., 57.)
    brick += kiln[..., None]*(1., 6., 9.)-clinker[..., None]*(41., 11., 8.)
    lime = (1+.138*scale+.154*grain)[..., None]*(136., 128., 107.)
    colour = (brick*(1-mortar[..., None])+lime*mortar[..., None])*(.694+.306*edge[..., None])
    colour += salt[..., None]*(32., 31., 31.)-bath[..., None]*(39., 23., 15.)
    roughness = .701+.048*grain+.073*mortar-.144*damp-.103*bath+.065*salt+.081*mortar
    height = .697*edge+.046*grain+.082*scale+.069*kiln-.115*pores-.207*chips
    return maps(colour, roughness, 0., height, .662+.338*edge-.18*chips-.19*pores)
