"""Habitation, cargo bays and approach strip along one edge of the dock."""
import numpy as np
from pressworks import Forge, X, Y, Z, sections
from channel import RIBS

PARAMS = {}


def blister(g, role, at, table):
    a = np.asarray(table)
    path = np.column_stack((a[:,1], a[:,0], a[:,2])) + at
    g.loft(role, sections(path, X, -Z, a[:,3], a[:,4], .21))


def bay(k, index):
    k.block('glacier', (48,0,-89), (62,319,66), 19)
    k.block('gilding', (46,0,-60), (75,304,6.5), 17)
    k.block('carbon', (17,0,-51), (96,325,13), 21)
    k.block('enamel', (15,0,-45), (94,320,7), 23)
    k.block('ivory', (35,0,-39), (12,283,6), 4)
    k.block('gilding', (34,0,-35.6), (3,262,1.9), .75)
    k.block('glacier', (-16,0,-42.5), (34,292,2.6), 8)
    k.bars('filament', [(11,9*j,-41.5) for j in range(-13,14)], (3,3,1.9))
    for height in (-103, -91, -79, -67):
        k.bars('filament', [(79., 9*j, height) for j in range(-15,16)
                             if (17*height+j*3+index)%11 not in (0,2,7)], (2,5.8,2.72))
    k.bars('gilding', [(79., t, -89) for t in (-128,-92,-56,-20,20,56,92,128)], (5,2.2,57))
    # Splayed launch canopies and the cut-back inner gallery.
    for side in (-1, 1):
        blade = k.local((0,0,0),(X,side*Y,Z))
        blister(blade, 'enamel', (0,0,0), [
            (1.4,75,-112,17,21),(42,96,-114,73,28),(78,108,-123,125,32),
            (114,110,-135,119,29),(143,94,-151,77,18),(172,76,-154,8,7)])
        deck = blade.local((108,78,-108),key=f"deck_{index+1}_{'n' if side>0 else 's'}")
        deck.spool('carbon',[(34,-11),(34,1),(30,6)],16)
        deck.spool('gilding',[(28,5),(32,6),(30,8),(27,9)],16)
        deck.spool('glacier',[(25,8),(24,10)],16)
        deck.spool('signal',[(17,9),(16,10.6),(14,10.6),(14,9),(17,9)],16,caps=False)
        deck.bars('ivory',[(0,(i-index*.5)*4,10.2) for i in range(index+1)],(13,2,1))
        deck.bars('signal',[(u,v,8.9) for u,v in ((20,17),(20,-17),(-20,17),(-20,-17))],(3,3,1.9))
        blade.spar('alloy',(81,21,-112),(131,56,-122),5,4)
        blade.spar('gilding',(154,77,-116),(113,33,-111),2,3)
        blade.spar("alloy", (125,91,-133), (36,155,-184), 24, 17)
        blade.spar("gilding", (153,88,-129), (41,167,-169), 5, 7)
        blade.spool('gilding', [(12,-4),(9,7),(4,14)], 10, at=(58,105,-45))
        blade.spool('alloy', [(4,9),(1,40)], 8, at=(58,105,-45))
        blade.block('signal', (58,105,-4), (3,3,6))
        blade.bars('alloy', [(-16, 16+i*9, -40.4) for i in range(13)], (23,3.6,2.6))
        blade.bars('signal', [(-30, 16+i*9, -41.1) for i in range(0,13,3)], (2.6,2.6,1.4))
        # Two slim rails above the open cradle, braced at the light posts.
        blade.spar("alloy", (-64,38,-73), (-64,140,-73), 4, 5)
        blade.spar("ivory", (-72,52,-65), (-72,132,-65), 5, 6)
        blade.bars("gilding",[(-71,y,-70) for y in (54,72,90,108,128)],(5,4,14))
    k.block('glacier', (-74,0,-92), (21,295,42), 6)
    k.block('gilding', (-85,0,-107), (6,264,6), 2)
    k.block('signal', (-86,0,-81), (4,276,4.8), 1)
    k.bars('filament', [(-84.7, 13*j,-94) for j in range(-10,11)], (4,8,4))
    k.block('enamel', (-73,0,-73), (27,299,11), 9)


def geometry():
    g = Forge("spine")
    blister(g, 'carbon', (0,0,0), [
        (-1074, -11,-166,10,6),(-997,-6,-139,101,62),(-918,0,-123,138,111),
        (-840,0,-123,153,132), (840,0,-123,153,132),(931,0,-132,122,103),
        (998,-3,-147,74,69),(1034,0,-167,16,19)])
    g.block('gilding', (9,0,-188), (55,1720,11), 23)
    g.block('glacier', (-21,0,-194), (48,1626,15), 21)
    g.block('signal', (-21,0,-202), (8,1566,4), 2.5)
    for i, (a, b) in enumerate(zip(RIBS, RIBS[1:])):
        bay(g.local((0, (a+b)*.5, 0), key=f"quay_{i+1}"), i)
    for hand, end in ((1,'stern'), (-1,'bow')):
        tip = g.local(axes=(X, hand*Y, Z), key=end)
        blister(tip, 'enamel', (0,0,0), [
            (812, 0,-72,135,29),(866,-4,-67,140,26),(971,-5,-94,99,23),
            (1025,0,-141,44,20),(1058,0,-156,11,9)])
        tip.spar('gilding', (-15,824,-53), (-13,958,-79), 13, 7)
        tip.spar('signal', (-63,839,-64), (-44,973,-96), 5, 7)
        tip.spool("glacier", [(22,-74),(26,-41),(17,-35)], 16, at=(14,881,0))
        tip.spool("filament", [(17,-36),(19,-30),(6,-22)], 16, at=(14,881,0))
        tip.spool("alloy", [(8,-27),(4,-5),(1.8,45)], 10, at=(14,881,0))
        tip.spool("ruby", [(2,43),(2,49)], 8, at=(14,881,0))
    return g


def build(p):
    return geometry().finish("viaduct")
