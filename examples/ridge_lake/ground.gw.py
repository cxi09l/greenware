from greenware import Asset, terrain
from valley import hillside, path_distance

PARAMS = {"seed": 8}


def meadow(p):
    x, y, z = p.at
    variation = .89 + .19*terrain.noise(x, y, seed=62, spacing=2.1)
    grass = (.168, .34, .102) if z < 4.2 else (.129, .235, .091)
    # Blend over several vertices to keep the bank legible from the far shore.
    def blend(a, b, t):
        t = max(0., min(1., t))
        return tuple(u * (1. - t) + v*t for u, v in zip(a, b))

    rgb = blend(grass, (.17, .202, .197), (p.slope_deg - 26) / 23)
    if x <= 0. and y <= 4.:
        rgb = blend(rgb, (.37, .285, .17), (.63 - z) / .4)
    rgb = blend(rgb, (.64, .41, .225), (1.12 - path_distance(x, y)) / .56)
    return tuple(v * variation for v in rgb)


def build(p):
    a = Asset("ground")
    ground = hillside(p.seed)
    a.material("grass", base_color="#ffffff", roughness=.95)
    a.material("lake", base_color="#ffffff", metallic=.08, roughness=.27)
    a.material("rock", base_color="#68544a", roughness=.95)
    def blue(depth):
        t = min(1., depth / 1.45)**.6
        return (.15 - .132*t, .46 - .32*t, .42 - .19*t)

    a.part(ground.mesh(tile=2., color=meadow), group="bank", material="grass")
    a.part(ground.water_mesh(color=blue), group="pool", material="lake")
    a.part(ground.skirt(bottom=-1.8), group="stone", material="rock")
    return a
