import math
from greenware import Asset, geom, simplify, sweep

PARAMS = {}


def build(p):
    a = Asset("strap_handle")
    a.material("glaze", base_color="#F0E7D5", roughness=0.20, metallic=0.0)
    ctrl = [
        (0.0, 0.040119, 0.192),
        (0.0, 0.073119, 0.204),
        (0.0, 0.119, 0.168),
        (0.0, 0.11424, 0.1008),
        (0.0, 0.093076, 0.0648),
        (0.0, 0.067576, 0.0552),
    ]
    path = geom.bezier(ctrl, samples=22)
    prof = geom.profile_rounded_rect(0.020, 0.008, radius=0.0035, corner_steps=2)
    scales = [
        (1.0 + 0.28 * (math.exp(-((k / (len(path) - 1)) / 0.14) ** 2)
                       + math.exp(-((1.0 - k / (len(path) - 1)) / 0.14) ** 2)), 1.0)
        for k in range(len(path))
    ]
    a.part(sweep(prof, path, scale=scales, crease_deg=55.0), group="handle", material="glaze")
    a.levels(count=3, handle=simplify(0.5))
    return a
