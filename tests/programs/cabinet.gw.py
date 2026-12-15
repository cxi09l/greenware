"""M0-17's asset: a cabinet whose parts move. The body is turned, so no joint's axis is the asset's own.

- a door hinged at its left edge about Z, its box drawn off-centre so the pivot is the edge, opening outward;
- a drawer sliding out along -Y, with a knob riding on it;
- a lid hinged at its back edge about X;
- a flap hinged on the lid's front edge about a slanted axis: a joint on a joint;
- a back panel sliding along X.
Every limit is lopsided, so a joint turned or slid the wrong way lands somewhere else."""
from greenware import Asset, box, cylinder, hinge, slide

PARAMS = {"width": 0.8, "depth": 0.45, "height": 0.9}


def build(p):
    w, d, h = p.width, p.depth, p.height
    asset = Asset("cabinet")
    body = asset.part(box(w, d, h, at=(0, 0, h / 2)), group="body", material="wood", turn=(0, 0, 25))
    door = asset.part(box(0.38, 0.02, 0.5, at=(0.19, 0, 0.25)), group="door", material="wood", on=body,
                      at=(-w / 2, -d / 2 - 0.012, 0.05), moves=hinge("z", angle=(-110, 12)))
    asset.part(box(0.02, 0.03, 0.12), group="handle", material="metal", on=door, at=(0.34, -0.025, 0.3))
    drawer = asset.part(box(0.34, 0.4, 0.12), group="drawer", material="wood", on=body,
                        at=(0.2, 0.0, 0.7), moves=slide("-y", travel=(-0.02, 0.33)))
    asset.part(cylinder(0.015, 0.03, axis="-y"), group="knob", material="metal", on=drawer, at=(0, -0.2, 0))
    lid = asset.part(box(w, d, 0.02, at=(0, -d / 2, 0.01)), group="lid", material="wood", on=body,
                     at=(0, d / 2, h), moves=hinge("x", angle=(-95, 4)))
    asset.part(box(0.3, 0.1, 0.012, at=(0, -0.05, 0.006)), group="flap", material="metal", on=lid,
               at=(0.1, -d, 0.02), moves=hinge((1, 0.3, 0.2), angle=(-35, 70)))
    asset.part(box(0.3, 0.01, 0.4), group="panel", material="wood", on=body, at=(0.1, d / 2 + 0.008, 0.3),
               moves=slide("x", travel=(-0.12, 0.2)))
    return asset
