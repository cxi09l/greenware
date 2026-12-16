"""Panel instrument. The opening, bezel and recessed face share a radius."""
from greenware import Asset, box, cut, cylinder, revolve

PARAMS = {"radius": 0.063, "fitted": True, "ticks": 12, "angle": 15.0}


def build(p):
    a = Asset("housing")
    a.material("enamel", base_color=(0.03, 0.21, 0.23, 1), roughness=0.32)
    a.material("brass", base_color=(0.74, 0.43, 0.14, 1), metallic=0.67)
    a.material("dial", base_color=(0.92, 0.88, 0.74, 1))
    r = p.radius
    z = 0.10
    case = cut(box(0.23, 0.064, 0.20, radius=0.014),
               cylinder(r, 0.090, axis="+y", sides=64, at=(0, -0.045, 0)))
    a.part(case, group="shell", material="enamel", at=(0,0,z))
    seat = r if p.fitted else r - 0.006
    profile = [(seat-0.005, 0.0), (seat-0.005, 0.049), (seat-0.003, 0.051),
               (seat+0.004, 0.051), (seat+0.007, 0.048), (seat+0.007, 0.044),
               (seat, 0.044), (seat, 0.0)]
    a.part(revolve(profile, axis="-y", sides=64), group="bezel", material="brass", at=(0,0.012,z))
    a.part(cylinder(seat-0.005, 0.006, axis="+y", sides=64), group="face", material="dial",
           at=(0,-0.0285,z))
    if p.fitted:
        a.part(box(0.208, 0.004, 0.178, radius=0.001), group="back", material="enamel", at=(0,0.034,z))
    import math
    for i in range(p.ticks):
        deg = i*360/p.ticks
        rad = math.radians(deg)
        a.part(box(0.0014,0.001,0.007), group="ticks", material="enamel",
               at=((seat-0.012)*math.sin(rad),-0.029,z+(seat-0.012)*math.cos(rad)), turn=(0,deg,0))
    theta = math.radians(p.angle)
    a.part(box(0.002,0.002,0.052), group="needle", material="brass",
           at=(0.016*math.sin(theta),-0.031,z+0.016*math.cos(theta)), turn=(0,p.angle,0))
    a.part(cylinder(0.005,0.006,axis="+y",sides=24), group="cap", material="enamel", at=(0,-0.033,z))
    return a
