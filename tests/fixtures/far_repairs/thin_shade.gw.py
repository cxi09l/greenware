from greenware import Asset, revolve, simplify

PARAMS = {}


def build(p):
    a = Asset("thin_shade")
    a.material("enamel", base_color="#244A3D", roughness=0.45, metallic=0.0)
    # Closed thin-walled (2.5 mm) conical shade profile with a rolled bottom rim.
    profile = [
        (0.032, 0.140),
        (0.035, 0.140),
        (0.042, 0.115),
        (0.095, 0.015),
        (0.112, 0.004),
        (0.115, 0.000),
        (0.112, -0.003),
        (0.107, 0.000),
        (0.092, 0.014),
        (0.040, 0.113),
        (0.032, 0.138),
    ]
    a.part(revolve(profile, sides=36), group="shade", material="enamel", at=(0, 0, 0.10))
    a.levels(count=3, shade=simplify(0.5))
    return a
