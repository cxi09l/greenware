"""The chapter ring. Both inlay and tooling are part of the PBR surface.

The ring is 24 metres around, so a single almost-square texture would smear
the numbers along their baseline. Here the entire face uses one narrow strip,
with the joint under a removable star stud. No installed typeface is needed.
"""
from math import pi

import numpy as np
from PIL import Image, ImageDraw

from glazes import textured, rgb, noise

HOURS = ("I", "II", "III", "IIII", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII")


def lettering():
    w, h, ss = 320, 64, 3
    mask = Image.new("L", (w*12*ss, h*ss))
    nib = ImageDraw.Draw(mask)

    def stroke(x1, y1, x2, y2, width):
        nib.line(tuple(round(k*ss) for k in (x1, y1, x2, y2)), 255, round(width*ss))

    def serifs(x, y):
        stroke(x-5.7, y, x+5.7, y, 1.9)

    for i, name in enumerate(HOURS):
        x = w*(i+.5)
        widths = [16 if t == "I" else 31 for t in name]
        x -= sum(widths)/2
        for letter, step in zip(name, widths, strict=True):
            mid = x+step/2
            if letter == "I":
                stroke(mid, 14, mid, 50, 4.3)
                serifs(mid, 14)
                serifs(mid, 50)
            else:
                a, b = mid-10, mid+10
                stroke(a, 14, mid if letter=="V" else b, 50, 4.7)
                stroke(b, 14, mid if letter=="V" else a, 50, 2.6)
                serifs(a, 14)
                serifs(b, 14)
                if letter == "X":
                    serifs(a, 50)
                    serifs(b, 50)
            x += step
    # Resampling only covers the generated tool paths.
    return np.asarray(mask.resize((w*12, h), Image.Resampling.LANCZOS), dtype="f4")/255.


def chapter():
    letters = lettering()
    h, w = letters.shape
    v, u = np.mgrid[:h, :w].astype("f4")
    u, v = (u+.5)/w, (v+.5)/h
    x = np.abs(12*u % 1.-.5)
    y = np.abs(v-.5)
    t = u*(2*pi*12)
    edge = (y>.376) & (y<.413)
    hashmark = (np.cos(48*t)>.63) & (y>.438)
    long = (np.cos(12*t)>.96) & (y>.408)
    fillet = np.abs(y-.126*np.sin(6*t)) < .014
    braid = np.abs(y-.183*np.sin(4*t)) < .022
    lathe = .026*np.sin(76*t+np.sin(12*pi*v))
    veins = noise(u, v, 58, 707)
    mid = noise(u, v, 17, 60)
    chips = np.random.default_rng(5041).normal(size=u.shape).astype("f4")
    gold = np.maximum(letters, ((fillet|braid)&(x>.159))|edge|hashmark|long)
    dust = np.clip(.73*veins+.49*chips+.38*mid-1.37, 0., 1.)
    blue = (1.+.114*mid+.19*veins+lathe)[..., None]*rgb("#123952")
    blue += dust[..., None]*rgb("#826E3A")
    ground = (1.-.014*chips+.037*veins)[..., None]*rgb("#FDD581")
    base = blue+gold[..., None]*(ground-blue)
    height = .118*gold+.014*veins+.007*chips-.004*dust
    rough = .243-.043*gold+.08*dust+.014*chips+.028*veins
    return textured(base, rough, .21+.757*gold, height)


def turned():
    """A warm alloy. Concentric tool marks catch a different light on each bevel."""
    v, u = np.mgrid[:256, :256].astype("f4")/256.
    patch = noise(u, v, 12, 320)
    oxide = noise(u, v, 55, 208)
    tool = np.sin(2*pi*(v*107+.07*patch+.14*oxide))
    grit = np.random.default_rng(620).normal(size=u.shape).astype("f4")
    pits = np.clip(-1.62-.6*grit-.44*patch-.55*oxide, 0., 1.)
    tint = 1.+.026*oxide+.009*tool+.013*grit-.32*pits
    colour = tint[..., None]*rgb("#F3B657")
    finish = .237+.021*patch+.018*oxide+.016*grit+.022*tool+.18*pits
    return textured(colour, finish, .951-.35*pits, .008*grit+.016*tool+.012*oxide-.11*pits)
