"""One open cradle. Each arch descends below the ship's after halo."""
import numpy as np
from pressworks import Forge, X, Y, Z, sections, unit

PARAMS = {}


def bow(k, role, start, end, radius, width, height, y=0, scale=1., pitch=5):
    a = np.radians(np.linspace(start, end, int(np.ceil((end-start)/pitch))+1))
    inward = np.column_stack((-np.sin(a), np.zeros_like(a), np.cos(a)))
    centre = 43*Z - inward*radius
    centre[:,2] -= 59*np.maximum(0., np.cos(a))**2
    centre[:,1] = y * (1. - .53*(np.abs(a)/np.radians(107))**3)
    taper = 1. - (1.-scale)*(np.abs(a)/np.radians(107))**3
    k.loft(role, sections(centre, Y, inward, width*taper, height*taper, .17))


def socket(k):
    """Two return hoses and tapered stays support a recessed electric shoe."""
    k.spar("carbon", (453,0,55), (333,0,55), 24, 22)
    k.spar("gilding", (448,0,59), (352,0,59), 27, 4.5)
    k.spar("alloy", (444,0,23), (352,0,52), 19, 11)
    housing = k.local((340,0,55),axes=(Y,-Z,-X))
    housing.spool("carbon", [(12,-54),(17,-26),(40,-6),(41,4),(31,17)], 14)
    housing.spool("enamel", [(19,-29),(36,-12),(41,-7),(39,6),(36,9)], 14)
    housing.spool("gilding", [(40,-5),(42,-2),(41,1),(39,3)],14)
    housing.spool("gilding", [(31,12),(36,15),(34,23),(29,25)],18)
    housing.spool("glacier", [(29,22),(32,26),(27,29)],18)
    housing.spool("signal", [(22,28),(23,32),(19,34)],18)
    housing.spool("carbon", [(13,32),(14,35),(9,38)],18)
    housing.spool("filament", [(7,37),(7,39)],12)
    k.bars("filament", [(399+5*j,0,66) for j in range(6)], (2.8,8,1.6))
    for side in (-1, 1):
        t = np.linspace(0,1,13)
        track = np.column_stack((347+92*t, np.zeros_like(t), 55+side*(15+85*t**2.4)))
        v = unit(np.gradient(track,axis=0))
        normal = np.cross(v,Y)
        thick = 8+21*np.abs(t-.38)**1.4
        k.loft("enamel", sections(track,Y,normal, 19+7*t, thick))
        k.loft("gilding", sections(track+side*normal*(thick[:,None]*.49),Y,normal, 8, 3))
        hose = np.column_stack((354+86*t, side*(14+4*np.sin(np.pi*t)), 55-22*np.sin(np.pi*t)))
        k.loft("alloy", sections(hose,Y,np.cross(unit(np.gradient(hose,axis=0)),Y),5,5,.3))
        tool = k.local((343,side*33,55), (X, -side*Z, side*Y))
        tool.spool('carbon', [(16,0),(18,3),(18,7),(15,9)], 14)
        tool.spool('gilding', [(12,8),(14,11),(11,13)], 14)
        tool.spool('signal', [(7,12),(6,14)], 12)
    # The index light and turned cap sit on the high, open end of the arch.
    f = k.local((434,0,181), (X*.9563+Z*.2924, Y, -X*.2924+Z*.9563))
    f.spool("carbon", [(16,-17),(14,2),(13,10),(8,16)], 12)
    f.spool("gilding", [(14,1),(15,5),(12,7)], 12)
    f.spool("signal", [(9,14),(8,20),(4,24)], 10)
    f.spool("alloy", [(5,23),(1,48)], 8)
    f.spool("ruby", [(1.4,46),(1.3,51)], 8)


def geometry():
    g = Forge("keel")
    bow(g, 'carbon', -107, 107, 454, 68, 51, scale=.47)
    bow(g, 'alloy', -102, 102, 417, 25, 18, scale=.55)
    bow(g, 'signal', -105, 105, 481, 6, 5, scale=.60)
    for hand, name in ((1,"starboard"), (-1,"port")):
        k = g.local(axes=(hand*X,Y,Z), key=name)
        for i in range(7):
            a = i*15 + .63
            b = (i+1)*15 - .63
            bow(k, 'enamel', a, b, 476, 73, 14, scale=.59, pitch=4)
            bow(k, 'gilding', a, b, 485, 9, 6, scale=.6, pitch=4)
            bow(k, 'enamel', a+1, b-1, 429, 52, 25, scale=.55, pitch=5)
            bow(k, 'signal', a+1, b-1, 407, 6, 4, scale=.77)
            bow(k, 'carbon', a-.85, a+.1, 439, 44, 61, pitch=2)
            for side in (-1, 1):
                bow(k, 'gilding', a-.2, b+.22, 460, 6, 10, side*34.7, pitch=5)
                bow(k, 'filament', a+2, b-2, 448, 5, 4.5, side*34.8)
        socket(k.local(key=name+'_jack'))
    return g


def build(p):
    return geometry().finish("saddle")
