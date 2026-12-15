"""Five uneven whorls and a short exposed trunk. Root at ground level."""
from math import pi, cos, sin

from greenware import Asset, cylinder, mesh

PARAMS = {"height": 4.7}


def build(p):
    a = Asset("spruce")
    h = p.height
    a.material("bark", base_color="#69442b")
    a.material("needles", base_color="#ffffff", roughness=.9)
    a.part(cylinder(.027*h, .78*h, sides=7), group="trunk", at=(0, 0, -.035*h), material="bark")
    for k in range(5):
        n = 16
        base, radius = (.14 + k*.15)*h, (.252 - k*.037)*h
        points = [(0, 0, min(h, base + .39*h)), (0, 0, base - .012*h)]
        colors = [(.079 + k*.008, .235 + k*.011, .147), (.013, .033, .029)]
        for i in range(n):
            t = 2*pi*i/n + k*.42
            r = radius * (1. if i % 2 else .69) * (1. + .06*sin(7*i + k))
            points.append((r*cos(t), r*sin(t), base + (.055 if i%2 == 0 else -.017)*h))
            colors.append((.023 + .008*k, .078 + .013*k, .065 + .012*k))
        faces = []
        for i in range(n):
            u, v = i + 2, (i+1) % n + 2
            faces.extend(((0, u, v), (1, v, u)))
        a.part(mesh(points, faces, colors=colors, crease_deg=28), group="crown", material="needles")
    return a
