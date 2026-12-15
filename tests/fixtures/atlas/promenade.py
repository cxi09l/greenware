"""One small module imported by both programs. Tiles use exact sRGB palette entries."""
import numpy as np
from greenware import Asset, box, declare

BLOCK = declare.family("promenade", module=declare.number(1.0, .25, 2.), palette={
    "awning": {"color": "#B84E2B", "roughness": .7, "metallic": 0.},
    "edge": {"color": "#F0CB82", "roughness": .7, "metallic": 0.},
    "trim": {"color": "#157381", "roughness": .7, "metallic": 0.},
})


def tiles():
    y, x = np.indices((32, 32))
    stripe = np.where(((x//8) % 2 == 0)[..., None], [184,78,43], [240,203,130])
    panel = np.where(((y < 5) | (x < 3))[..., None], [240,203,130], [21,115,129])
    return {"awning": stripe.astype(np.uint8), "trim": panel.astype(np.uint8)}


def make(name, p, reverse=False):
    a = Asset(name)
    maps = tiles()
    a.palette(p.palette)
    if p.fault == "pixel":
        maps["trim"][7, 8] = [0, 0, 255]
    if p.packed:
        change = {"awning": maps["trim"]} if p.swap else None
        a.atlas("street", maps, replace=change, roughness=.2 if p.fault == "finish" else .7)
    else:
        for role, tile in maps.items():
            a.material(role, base_map=tile, roughness=.7, metallic=0.)
    for i, role in enumerate(("awning","trim") if not reverse else ("trim","awning")):
        s = p.module
        a.part(box(s,s,s), group=role, material="street" if p.packed else role,
               region=role if p.packed else None, at=((i-.5)*1.08*s, 0, s/2))
    if p.strict:
        a.targets(palette=True, texels_per_metre=(31,33))
    return a
