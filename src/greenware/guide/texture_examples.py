"""Copyable NumPy examples for discover. Each runs in an ordinary program with an Asset called asset."""

_START = """import numpy as np
rng = np.random.default_rng(17)
y, x = np.indices((128, 128))
"""
_END = """pixels = np.rint(rgb).clip(0, 255).astype(np.uint8)
asset.material('{name}', base_map=pixels, roughness={roughness}, metallic={metallic})"""

_EXAMPLES = {
    "quilt": ("Quilted cloth", "Stagger two diagonal seams and shade the puff between them.", .94, 0, """
u, v = (x + y) % 32, (x - y) % 32
puff = np.sin(np.pi*u/32) * np.sin(np.pi*v/32)
thread = ((u < 2) & (v % 8 < 5)) | ((v < 2) & (u % 8 < 5))
shade = .72 + .28*puff + rng.normal(0, .022, x.shape)
rgb = np.where(thread[..., None], [254, 209, 153], shade[..., None] * [175, 64, 48])
"""),
    "panels": ("Painted panels", "Vary the enamel panel by panel. Give the seam a lip and an inset fastener.", .48, 0, """
u, v = x % 32, y % 64
shade = rng.uniform(.85, 1., (2, 4))[y//64, x//32]
shade[(u == 1) | (v == 1)] = 1.24
shade[(u == 0) | (v == 0)] = .42
stud = (np.minimum(u, 32-u)-4)**2 + (np.minimum(v, 64-v)-4)**2 <= 2
rgb = np.where(stud[..., None], [170, 178, 173], shade[..., None] * [66, 122, 134])
"""),
    "brushed-metal": ("Brushed metal", "Lay fine scratches along a grain by averaging neighbouring samples.", .36, 1, """
noise = rng.normal(0, 1, x.shape)
grain = sum(np.roll(noise, i, axis=1) for i in range(12)) / np.sqrt(12)
shade = 1. + .06*grain + rng.normal(0, .035, (128, 1))
rgb = shade[..., None] * [189, 187, 179]
"""),
    "bark": ("Ribbed bark", "Bend grooves along a trunk and break them with short grain.", .93, 0, """
u = x + 2.8*np.sin(y*np.pi/32) + 1.6*np.sin((x+y)*np.pi/16)
phase = u*np.pi/8 + rng.normal(0, .09, x.shape)
grooves = np.exp(-15 * (1 + np.cos(phase)))
grain = rng.normal(0, .05, x.shape) + rng.normal(0, .07, (16, 128))[y//8, x]
shade = .92 + .12*np.sin(phase) - .44*grooves + grain
rgb = shade[..., None] * [119, 84, 58]
"""),
    "stone": ("Speckled stone", "Build up periodic mineral veins over a finer grain.", .86, 0, """
vein = np.sin((2*x+y)*np.pi/32 + 1.6*np.sin(y*np.pi/16) + .5*np.sin(x*np.pi/8))
grain = rng.normal(0, .065, x.shape)
shade = .93 + grain + .16*np.exp(-60*vein**2)
shade[rng.random(x.shape) < .025] *= .65
rgb = shade[..., None] * [164, 159, 147]
"""),
    "dither": ("Two-colour dither", "Keep a blend on two exact palette colours by varying their proportions.", .7, 0, """
mix = .5 - .42*np.cos(x*np.pi/64)
light = rng.random(x.shape) < mix
rgb = np.where(light[..., None], [240, 203, 130], [184, 78, 43])
"""),
}


def examples():
    for key, (name, summary, roughness, metallic, code) in _EXAMPLES.items():
        yield key, name, summary, _START + code.lstrip() + _END.format(
            name=key.replace("-", "_"), roughness=roughness, metallic=metallic)
