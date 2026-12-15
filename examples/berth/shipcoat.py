"""Recessed access panels, ceramic hull plating and illuminated lenses."""
from functools import lru_cache
import numpy as np

FINISH = {
    'enamel': ('#B8C6CE', .324, .32),
    'carbon': ('#243140', .386, .714),
    'glacier': ('#102B3D', .184, .57),
    'alloy': ('#7C8A9B', .318, .81),
    'gilding': ('#D3A15A', .246, .922),
    'ivory': ('#EBE9DB', .264, .408),
    'signal': ('#2DBDF6', .262, .344, 2.12),
    'filament': ('#FFAE5E', .284, .313, 1.55),
    'ruby': ('#FF5834', .353, .214, 2.51),
}


def plated(role, width=384):
    code, gloss, metal = FINISH[role]
    rng = np.random.default_rng(351 if role == 'carbon' else 42)
    v, u = (np.mgrid[:width,:width].astype('f4')+.5)/width
    nx, ny = (6, 8) if role == 'carbon' else (4, 6)
    y = v*ny
    x = u*nx + .5*(np.floor(y)%2)
    row = np.floor(y).astype(int)
    col = np.floor(x).astype(int)%nx
    a, b, c = rng.random((3,ny,nx), dtype='f4')[:, row, col]
    s = abs(x%1.-.5)
    t = abs(y%1.-.5)
    side = np.maximum(s, t)
    groove = np.clip((side-.483)*88, 0, 1)
    lip = np.clip(1.-abs(side-.448)*84, 0, 1)
    hatch = np.maximum(np.maximum(s-.32,t-.21), s+t-.46)
    rebate = (a>.71)*np.clip(1.-abs(hatch)*59, 0, 1)
    slots = (a>.9)*(hatch<-.035)*np.clip(.3+np.cos(29*np.pi*t), 0, 1)
    bolts = np.clip(1.-np.hypot(s-.39,t-.392)*44, 0, 1)
    sign = (b>.64)*(s<.172)*(abs(y%1.-.825)<.025)
    noise = rng.standard_normal(a.shape, dtype='f4')
    pits = .38*groove + .53*slots + .24*bolts + .26*rebate
    weight = 1+(c-.5)*(.229 if role=='carbon' else .119) - pits + .045*lip + .008*noise
    base = weight[...,None]*np.array(list(bytes.fromhex(code[1:])))
    base[sign] = (175, 131, 71)
    orm = np.stack((1.-.84*pits, gloss+.28*pits+.018*noise, metal-.16*pits),-1)
    h = .022*lip-.667*pits + .014*noise
    du = np.roll(h,1,1)-np.roll(h,-1,1)
    dv = np.roll(h,-1,0)-np.roll(h,1,0)
    scale = 127./np.sqrt(du*du+dv*dv+1.)
    bump = np.rint(128+np.stack((du*scale,dv*scale,scale), -1)).astype('u1')
    packed = np.clip(orm*255,0,255).astype('u1')
    return dict(base_color="#FFFFFF", base_map=np.clip(base,0,255).astype('u1'),
                roughness=1., metallic=1., mr_map=packed, normal_map=bump,
                occlusion_map=packed, occlusion_strength=.74)


@lru_cache(maxsize=None)
def material(name):
    if name in ('carbon','enamel'):
        return plated(name)
    code, rough, metal, *light = FINISH[name]
    kwargs = dict(base_color=code, roughness=rough, metallic=metal)
    if light:
        kwargs.update(glow=code, glow_strength=light[0])
    return kwargs
