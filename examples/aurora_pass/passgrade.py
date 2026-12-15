"""One source of truth for the platform cut, footpath, ridges and planted roots."""
from math import sin, cos
from greenware import terrain


def mountain(x, y):
    def lump(x0, y0, z, a, b):
        return z - abs(x-x0)*a - abs(y-y0)*b
    if y < -1:
        return -.945 - max(0,-4.35-y)*.35
    if y <= 2.5:
        return -.92 + min(1,(y+1)*.64)*.825
    rolling = (y-2.5)*.227 + .45*sin(x*.74+y*.46) + .31*cos(1.31*x-.82*y)
    hills = max(lump(-6.75,10.5,5.75,1.2,1.17), lump(-3,11.5,4,.95,.89),
                lump(2.75,12.5,6.5,1,.86), lump(6.8,11.,4.7,.89,.93))
    return max(rolling, hills)+.38*terrain.noise(x,y,seed=107,spacing=.87)


def pass_ground():
    g = terrain.Ground.from_function(mountain, origin=(-9,-5), cells=(36,36), cell=.50)
    return g.trail([(4.72,2.5,-.014),(4.72,3.5,.04),(5.5,4.9,.41),(7.6,5.8,.86),(9,7,1.23)],
                   width=1.54, shoulder=1.3)
