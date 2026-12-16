"""Wearable cuff. One continuous profile controls thickness at both rounded ends."""
from greenware import Asset, revolve

PARAMS = {"radius": 0.034, "wall": 0.004, "fitted": True}


def build(p):
    a = Asset("cuff")
    a.material("leather", base_color=(0.28, 0.066, 0.034, 1), roughness=0.74)
    a.material("copper", base_color=(0.9, 0.41, 0.13, 1), metallic=0.68)
    r = p.radius
    outside = r + p.wall
    end = 0.024
    edge = 0.001
    profile = [(r,-end), (r,end), (outside-edge,end), (outside,end-edge),
               (outside,-end+edge), (outside-edge,-end)]
    a.part(revolve(profile, angle=310, sides=96), group="band", material="leather",
           at=(0,0,end), turn=(0,0,-65))
    lip = outside if p.fitted else outside+0.004
    for z in (-end+0.004, end-0.004):
        strip = [(lip,-0.0015), (lip,0.0015), (lip+0.001,0.001), (lip+0.001,-0.001)]
        a.part(revolve(strip + strip[:1], angle=310, sides=96), group="trim", material="copper",
               at=(0,0,z+end), turn=(0,0,-65))
    return a
