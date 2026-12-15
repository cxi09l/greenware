"""A workshop inspection lamp. Metres, +Z up. Grab at the arch and tilt about the two silver knobs."""
from greenware import Asset, bevel, box, chamfer, cut, cylinder, drop, fillet, hinge

PARAMS = {"width": .32, "radius": .012, "paint": "#E89B29"}


def build(p):
    w = p.width
    if not .25 <= w <= .55:
        raise ValueError("Use a lamp width of 0.25 to 0.55 m so the arch clears the knobs.")
    a = Asset("worklight")
    a.material("enamel", base_color=p.paint, metallic=.18, roughness=.35)
    a.material("rubber", base_color="#23313A", roughness=.84)
    a.material("steel", base_color="#647581", metallic=.76, roughness=.34)
    a.material("lens", base_color="#FFEBC2", roughness=.23)
    a.material("bulb", base_color="#FFCF73", roughness=.28)

    foot = a.part(fillet(box(w + .085, .158, .026, at=(0, 0, .013)), .009, edges="sides"),
                  group="foot", material="rubber")
    a.part(chamfer(box(w + .065, .135, .014), .004, edges="top"),
           group="stand", material="enamel", on=foot, at=(0, 0, .031))
    # A real hole in each upright. The boss and the lamp pivot share a centre line.
    pivot = .189
    upright = box(.015, .065, .192, at=(0, 0, .130))
    bore = cylinder(.013, .045, axis="+x", at=(-.0225, 0, pivot))
    cheek = chamfer(cut(upright, bore), .002)
    for sign in (-1, 1):
        a.part(cheek, group="yoke", material="enamel", on=foot, at=(sign * (w / 2 + .018), 0, 0))
        a.part(cylinder(.012, .034, axis="+x"), group="axle", material="steel",
               on=foot, at=(sign * (w / 2 + .014) - .017, 0, pivot))
        a.part(bevel(cylinder(.022, .012, axis="+x", sides=16), .0015, segments=1),
               group="knob", material="steel", on=foot, at=(sign * (w / 2 + .032) - .006, 0, pivot))
    head = a.part(fillet(box(w, .088, .201), p.radius), group="case", material="enamel",
                  at=(0, 0, pivot), moves=hinge("x", angle=(-35, 55)), on=foot)
    a.part(box(w - .025, .015, .177, radius=.006), group="gasket", material="rubber",
           on=head, at=(0, -.049, 0))
    a.part(box(w - .052, .008, .145, radius=.003), group="diffuser", material="lens",
           on=head, at=(0, -.058, 0))
    for i in range(5):
        for j in (-1, 0, 1):
            a.part(cylinder(.012, .002, axis="-y", sides=12), group="led", material="bulb",
                   on=head, at=((i - 2) * (w - .103) / 4, -.062, .044 * j))
    for i in range(9):
        a.part(box(.009, .018, .135), group="fins", material="steel",
               on=head, at=((i - 4) * (w - .10) / 8, .052, 0))
    for sign in (-1, 1):
        a.part(box(.018, .028, .065), group="handle", material="rubber",
               on=head, at=(sign * .075, 0, .128))
    a.part(fillet(box(.168, .032, .025), .009, edges="sides"), group="handle", material="rubber",
           on=head, at=(0, 0, .172))
    a.attach("grip", on=head, at=(0, 0, .172))
    a.attach("light", on=head, at=(0, -.066, 0))
    a.collision(groups=["foot"], shape="box")
    a.levels(3, led=drop(from_level=1), fins=drop(from_level=2))
    return a
