"""The low keel track. Twin ducts carry services between the cradle ribs."""
from pressworks import Forge, X, Y, Z, sections
from channel import RIBS

PARAMS = {}


def geometry():
    g = Forge("keel")
    stations = (-1005,-898,-760,760,898,1005)
    table = [(0,y,z) for y,z in zip(stations,(-421,-405,-398,-398,-405,-421))]
    g.loft('carbon', sections(table, X,-Z,[31,108,157,157,108,31],[21,71,98,98,71,21]))
    g.block("glacier", (0,0,-356), (86,1660,34), 31)
    g.block("signal", (0,0,-338), (13,1616,4), 4)
    g.block("enamel", (0,0,-444), (78,1597,25), 25)
    g.block("gilding", (0,0,-457), (17,1522,4), 7)
    for i,(a,b) in enumerate(zip(RIBS, RIBS[1:])):
        rail = g.local((0,(a+b)/2,0), key=f"drive_{i+1}")
        for side in (-1,1):
            rail.block("enamel", (side*61,0,-347), (33,299,18), 14)
            rail.block("gilding", (side*54,0,-337), (7,291,6), 3)
            rail.bars("alloy", [(side*80,t,-391) for t in range(-130,131,20)], (15,9,44))
            rail.bars("filament", [(side*80,t+10,-389) for t in range(-130,131,20)], (9,6,31))
            for j in (-1,0,1):
                rail.spar('alloy', (side*48,j*73-32,-335), (side*3,j*73,-333), 13, 9)
                rail.spar('signal', (side*36,j*73-23,-330.7), (side*4,j*73,-329.3), 4, 2.6)
    for side in (-1,1):
        g.spar("gilding", (0,side*817,-351), (0,side*973,-399), 31, 19)
        g.spar("signal", (0,side*853,-349), (0,side*977,-393), 8, 7)
    return g


def build(p):
    return geometry().finish("spine")
