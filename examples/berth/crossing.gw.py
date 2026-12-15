"""A navigation ring. The four illuminated shoes align with the beacon survey."""
from math import sin, cos
import numpy as np
from pressworks import Forge, X, Y, Z, TAU, sections

PARAMS = {}


def curve(k, role, r, y, breadth, thick, start, end, count, tail=1., flare=0.):
    a = np.linspace(start, end, count+1) * TAU/360
    normal = np.column_stack((np.cos(a), np.sin(a), 0*a))
    t = np.linspace(0, 1, count+1)
    envelope = 1.-(1.-tail)*t*t
    c = (r + flare*np.sin(t*np.pi))[:,None]*normal - y*Z
    k.loft(role, sections(c, Z, normal, breadth*envelope, thick*envelope))


def geometry():
    g = Forge("ring")
    k = g.local(axes=(X,Z,-Y))
    k.spool("carbon", [(970,-21),(1008,-28),(1026,-17),(1026,17),
                       (1008,28),(970,21),(964,11),(964,-11),(970,-21)], 144, caps=False)
    # Recessed continuous guide, visible from an approaching or returning ship.
    for sign in (-1,1):
        side = k.local(axes=(X,Y,sign*Z))
        side.spool("signal", [(966,17),(980,19),(980,26),(966,26),(966,17)], 144, caps=False)
        side.spool("gilding", [(1004,25),(1016,17),(1014,28),(1007,31),(1004,25)], 144, caps=False)
    for j in range(4):
        a = .25*TAU*j
        radial = X*cos(a)+Y*sin(a)
        tangential = -X*sin(a)+Y*cos(a)
        quarter = k.local(axes=(radial,tangential,Z),key=f"beacon_{j+1}")
        quarter.block("enamel", (1038,0,0),(138,147,118),34)
        quarter.block("gilding", (1033,0,0),(104,151,51),21)
        quarter.block("carbon", (1040,0,0),(126,89,136),23)
        quarter.block("glacier", (979,0,0),(56,134,109),17)
        for sign in (-1,1):
            s = quarter.local(axes=(X,Y,sign*Z))
            s.block("signal",(963,0,49),(21,102,17),6)
            s.spool("gilding",[(35,62),(32,72),(24,76)], 12, at=(1037,0,0))
            s.spool("filament",[(21,75),(16,81)], 12, at=(1037,0,0))
            arc = quarter.local(axes=(X,sign*Y,Z))
            curve(arc, "enamel", 1031, 0, 84, 41, 3, 40, 12, .19, 45)
            curve(arc, "gilding", 1048, 0, 26, 13, 3, 37, 11, .38, 42)
            curve(arc, "signal", 1007, 32, 12, 20, 4, 40, 13, .65)
            for degree in (10,20,30):
                curve(arc, "carbon", 1029, 0, 61, 90, degree-1.1, degree+1.1, 1)
                curve(arc, "filament", 1041, 31, 7, 27, degree-.59, degree+.59, 1)
        tip = quarter.local((1074,0,0),axes=(Y,Z,X))
        tip.spool("alloy", [(40,0),(31,47),(11,107),(3,197)], 10)
        tip.spool('gilding', [(29,53),(26,68)], 10)
        tip.spool('ruby', [(5,190),(3,208)], 8)
    return g


def build(p):
    return geometry().finish("crossing")
