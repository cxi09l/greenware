"""A paired wing of thermal collectors and a long-range tracking dish."""
from pressworks import Forge, X, Y, Z
from terminal import terrace, needle, aerial

PARAMS = {}


def geometry():
    g = Forge("station")
    g.spool("carbon",[(9,-218),(25,-131),(44,-48),(53,23),(25,151),(11,184)],16)
    terrace(g.local((0,0,22)), 104, 16, 2, 14)
    terrace(g.local((0,0,-94)), 73, 12, 2, 11)
    aerial(g.local((0,-28,194),(X,.8*Y+.6*Z,.8*Z-.6*Y)),125)
    needle(g.local((0,0,-181),(X,-Y,-Z)), 164, 28)
    for hand, name in ((-1,'west'),(1,'east')):
        k = g.local(axes=(hand*X,Y,Z),key=name)
        k.spar('alloy',(24,0,-12),(382,0,-12), 15,15)
        k.spar('gilding',(40,0,-92),(154,0,-18), 9, 8)
        for side in (-1,1):
            a = k.local((0,0,-12),axes=(X,side*.6*Y+side*.8*Z, .6*Z-.8*Y))
            for i in range(5):
                at = 160+i*48
                a.block("gilding", (at,56,0), (48,112,5), 6)
                a.block("glacier", (at,56,0), (44,108,7), 3)
                a.bars("alloy", [(at,t,3.48) for t in range(11,104,13)], (43,.55,.77))
        k.block("signal",(378,0,-12), (6,11,12), 2)
    return g


def build(p):
    return geometry().finish("relay")
