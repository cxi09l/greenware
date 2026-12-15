"""M0-12's asset: a block with a round port through it, front to back, and a slot through it, top to
bottom, both cut through manifold3d."""
from greenware import Asset, box, cut, cylinder

PARAMS = {"width": 0.30, "depth": 0.20, "height": 0.15, "port": 0.04}


def build(p):
    asset = Asset("port")
    port = cylinder(radius=p.port, length=p.depth + 0.1, axis="+y", at=(-0.06, -p.depth / 2 - 0.05, 0))
    slot = box(0.04, 0.12, p.height + 0.1, at=(0.08, 0, 0))
    block = cut(box(p.width, p.depth, p.height), port, slot)
    asset.part(block, group="block", material="stone", at=(0, 0, p.height / 2))
    return asset
