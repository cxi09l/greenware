from greenware import Asset, box, drop, revolve, show_from

PARAMS = {}


def build(p):
    a = Asset("standin_lamp")
    a.material("iron", base_color="#23282D", roughness=0.45, metallic=0.85)
    a.material("enamel", base_color="#244A3D", roughness=0.45, metallic=0.0)
    post = a.part(box(0.05, 0.05, 0.42), group="post", material="iron", at=(0, 0, 0.21))
    # Detailed level-0 shade (~15 cm across) replaced by a coarser stand-in of nearly identical size.
    detailed = [
        (0.025, 0.120), (0.028, 0.120), (0.075, 0.000), (0.071, 0.000), (0.025, 0.116),
    ]
    coarse = [
        (0.025, 0.118), (0.028, 0.118), (0.074, 0.001), (0.070, 0.001), (0.025, 0.115),
    ]
    a.part(revolve(detailed, sides=32), group="shade", material="enamel", on=post, at=(0, -0.10, 0.14))
    a.part(revolve(coarse, sides=10), group="shade_far", material="enamel", on=post, at=(0, -0.10, 0.14))
    a.levels(count=2, shade=drop(1), shade_far=show_from(1))
    return a
