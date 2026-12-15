"""Paired solar channel marks. A pearl beacon above a suspended sensor."""
from pressworks import Forge, X, Y, Z

PARAMS = {}


def geometry():
    g = Forge("mark")
    g.spool('carbon', [(4,-122),(9,-78),(23,-47),(32,-24),(30,7),(18,29),(11,51)], 12)
    g.spool('gilding', [(13,-71),(11,-58)], 12)
    g.spool('enamel', [(24,-46),(36,-22),(34,-14),(27,-9)], 12)
    g.spool('signal', [(28,3),(33,6),(33,17),(23,19)], 12)
    g.spool('enamel', [(23,16),(25,25),(20,30),(13,53)], 12)
    g.spool('gilding', [(12,47),(19,55),(16,60)], 12)
    g.spool('filament', [(15,57),(19,71),(13,81),(5,86)], 12)
    g.spool('alloy', [(6,82),(2,122)], 8)
    g.spool('ruby', [(3,119),(2,129)], 8)
    for sign in (-1,1):
        s = g.local(axes=(sign*X,Y,Z))
        s.spar('alloy', (18,0,-15), (90,0,32), 9, 9)
        s.spar('glacier', (38,0,-1), (101,0,39), 46, 6)
        s.spar('gilding', (26,0,-14), (67,0,6), 6, 7)
        s.block('signal',(101,0,39),(9,46,9), 3)
    return g


def build(p):
    return geometry().finish("pilot")
