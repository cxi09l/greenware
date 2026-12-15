"""A brass wind rose and vitreous mosaic laid in concentric courses.

There is one colour and material identity per tessera. Joint relief comes from the
local cut of each tessera. The waves, bearings and star remain parametric.
"""
from math import pi
import numpy as np

from glazes import rgb, textured


STONES = np.array([rgb(c) for c in (
    "#1A2D3B", "#D9CEAF", "#A96738", "#D39742", "#397870", "#DDB366",
    "#172329", "#4F5361", "#EEDDAA", "#A1B3A2", "#967953", "#233E4D",
)])


def field(r, a, x, y):
    """One tile centre. Sixteen points sit in a border of running waves."""
    sector = np.remainder(8*a/pi+.5, 1) - .5
    index = np.rint(a*8/pi).astype("i4")
    code = np.full_like(index, 0)
    gold = np.zeros_like(index, dtype=bool)

    def lay(where, pigment, metal=False):
        code[where] = pigment if np.ndim(pigment)==0 else pigment[where]
        gold[where] = metal

    def ring(center, half, pigment, metal=False):
        lay(np.abs(r-center)<half, pigment, metal)

    # Square spandrels outside the circle, cross-banded in black and brass.
    edge = np.maximum(abs(x), abs(y))
    lay(r > 3.961, 7)
    lay((r > 3.966) & (np.sin(12*a+12*r)>.294), 6)
    lay(edge>4.111, 1)
    lay(edge>4.194, 6)
    lay((edge>4.238) & (edge<4.314), 5, True)
    lay(edge>4.329, 0)

    ring(3.858, .121, 2)
    ring(3.917, .036, 5, True)
    ring(3.814, .043, 6)
    ring(3.716, .029, 8)
    ring(3.474, .204, 11)
    wave = np.sin(32*a+3.2*(r-3.51))
    companion = np.cos(32*a+pi*.2)
    lay(np.abs(r-3.476-.122*wave)<.047, 5, True)
    lay(np.abs(r-3.476+.113*companion)<.023, 1)
    ring(3.221, .052, 3, True)
    ring(3.123, .031, 6)
    # Quarter-hour teeth alternate with longer bearings.
    ticks = (r>2.939) & (r<3.105) & (np.cos(a*128)>.46)
    lay(ticks, 1)
    lay((r>2.841) & (r<3.12) & (np.cos(a*32)>.979), 5, True)
    lay((r<2.859) & (r>1.138), np.where(np.cos(16*a)>.0, 4, 11))
    ring(2.813, .037, 3, True)
    ring(2.593, .033, 9)
    ring(2.131, .026, 5, True)
    ring(1.213, .043, 1)
    # The split diagonal in each point is deliberately opposite across north.
    length = np.choose(index%4, [3.106, 2.042, 2.706, 2.042])
    blade = 1.014 + (length-1.014)*(1.-np.abs(sector*2))**2.68
    lay(r<blade+.038, 6)
    lay(r<blade, 5, True)
    lay(r<blade-.129, np.where(sector>0., 8, 2))
    lay((r<blade-.257) & (index%2==1), np.where(sector>0., 7, 1))
    ring(.823, .113, 6)
    ring(.907, .04, 3, True)
    lay(r<.756, 11)
    lay(r<.35+.366*np.maximum(0., np.cos(24*a))**1.52, 5, True)
    lay(r<.359, 2)
    lay(r<.294, 5, True)
    lay(r<.187, 8)
    return code, gold


def frac(x):
    return x-np.floor(x)


def mosaic(n=1024):
    """Concentric, slightly irregular glass tiles, with the brass edges kept continuous."""
    spacing = .049
    axis = (np.arange(n, dtype="f4")+.5)/n*8.8 - 4.4
    colour = np.empty((n, n, 3), dtype="f4")
    rough = np.empty((n, n), dtype="f4")
    metal, height, ao = [np.empty_like(rough) for _ in range(3)]
    for row in range(0, n, 128):
        sl = slice(row, row+128)
        x, y = np.meshgrid(axis, -axis[sl])
        r, a = np.hypot(x,y), np.arctan2(x,y)
        k = np.floor(r/spacing)
        radius = (k+.5)*spacing
        div = np.maximum(np.rint(2*pi*radius/spacing), 6.)
        f = a*div/(2*pi)+.5*(k%2)
        j = np.floor(f)
        theta = (j+.5-.5*(k%2))*(2*pi/div)
        u, v = frac(f), frac(r/spacing)
        contact = np.minimum.reduce((u, v, 1-u, 1-v))
        code, inlay = field(radius, theta, x, y)
        actual, gold = field(r, a, x, y)
        code[gold | inlay] = actual[gold | inlay]
        shade = np.cos(k*8.651+(j%div)*15.337)
        grit = np.sin(x*277)*np.cos(y*351)
        seam = np.clip((.068-contact)*19, 0, 1)*(1.-.86*gold)
        light = 1.+(.074*shade+.031*np.sin(44.*r+8*a))*(1.-.77*gold)
        colour[sl] = STONES[code]*light[..., None]*(1.-.503*seam[..., None])
        rough[sl] = .306+.046*shade+.184*seam-.097*gold
        metal[sl] = .034+.87*gold
        height[sl] = -.137*seam+.008*shade+.037*gold
        ao[sl] = 1-.167*seam
    return textured(colour, rough, metal, height, ao)


def frieze():
    """A rising and receding wave braid followed by two shoals of small fish."""
    v, u = np.mgrid[0:384, 0:512].astype("f4")
    # Slender cut tiles and staggered joints follow the two wave fronts.
    u, v = (u+.5)/512, (v+.5)/384
    bend = .05*np.sin(4*pi*u)
    k = (v+bend)*46.
    j = 63*u+.5*(np.floor(k)%2)
    du, dv = abs(frac(j)-.5), abs(frac(k)-.5)
    grout = np.clip((np.maximum(du,dv)-.41)*11.1, 0, 1.)
    a = (np.floor(j)+.5-.5*(np.floor(k)%2))/63
    b = (np.floor(k)+.5)/46 - .05*np.sin(4*pi*a)
    x = 2*pi*a
    tint = np.sin(13.422*np.floor(k)+29.337*np.floor(j))
    terracotta = np.full_like(k, 0, dtype="i4")
    terracotta[np.cos(4*x+4*b)>.2] = 11
    rim = np.minimum(b,1-b)
    terracotta[rim<.136] = 6
    terracotta[(rim<.089)&(rim>.049)] = 3
    terracotta[(rim<.068)&(rim>.03)&(np.cos(12*x)>0)] = 8
    for side in (-1,1):
        # Breakers curl up in the same direction as the returning bronze volutes.
        arc = .5+.208*side*np.sin(x)
        terracotta[abs(b-arc)<.069] = 6
        terracotta[abs(b-arc)<.048] = 5 if side<0 else 9
        terracotta[abs(b-arc)<.019] = 8 if side<0 else 3
        for q in (0, .5):
            s = (a-q+.27)%1-.5
            yy = (b-.5)*side-.349
            fish = ((s/.086)**2+(yy/.041)**2<1)|((s<-.061)&(s>-.106)&(abs(yy)<-(s+.061)))
            terracotta[fish] = 3
    shell = ((a% .5)-.25)/.113
    inner = (b-.5)/.132
    rho = np.hypot(shell,inner)
    wave = np.arctan2(shell, inner)
    terracotta[rho<1.14]=6
    terracotta[(rho<1.)&(rho>.76)] = 3
    terracotta[rho<.58+.192*np.cos(wave*6)] = 8
    terracotta[rho<.35] = 2
    metal = (terracotta==3)|(terracotta==5)
    colour = STONES[terracotta]*(1.+.104*tint-.396*grout)[...,None]
    return textured(colour, .328+.06*tint+.204*grout, .043+.72*metal,
                    -.152*grout+.03*tint, 1-.21*grout)
