"""A field worker under a sun hat. Facial features follow the same sections as the cheeks."""
import numpy as np

from cut import belt, rows, section

HAIR, LINE = "#261d20", "#4d2521"
PROFILE = np.array([
    [1508, -61, 18, 33], [1517, -50, 37, 59], [1536, -29, 55, 81],
    [1560, -21, 67, 92], [1593, -16, 79, 96], [1624, -13, 79, 95],
    [1648, -12, 80, 98], [1678, -7, 84, 97], [1703, -8, 72, 80],
    [1732, -7, 39, 42], [1740, -5, 8, 9],
])


def cheek(x, z):
    def spot(dx, dz, w, h):
        return np.exp(-((abs(x)-dx)/w)**2-((z-dz)/h)**2)

    return (7*spot(0, 1621, 10, 31)+20*spot(0, 1588, 12, 12)+9*spot(10, 1581, 9, 7)
            +5*spot(0, 1555, 23, 9)-6*spot(33, 1621, 17, 14)+6*spot(37, 1594, 21, 20)
            +4*spot(32, 1642, 24, 9)+4*spot(1, 1523, 28, 11))


def features(s, skin):
    z = np.linspace(1508, 1740, 67)
    y, w, h = section(PROFILE, z)
    surface = rows(np.column_stack((z, z*0, y, w, h)), 80)
    x, front, height = surface.transpose(2, 0, 1)
    front -= cheek(x, height)*np.clip((-front-44)/32, 0., 1.)
    s.piece("complexion", "skin", skin, "head", surface)
    s.piece("throat", "skin", skin, lambda p: belt(p[:, 2], "neck", "head", 1490, 1552),
            rows([(1451, 0, -7, 59, 62), (1488, 0, -10, 49, 56), (1532, 0, -12, 47, 57),
                  (1570, 0, -13, 51, 55)]))

    def on_face(x, z, raised):
        cy, width, depth = section(PROFILE, z)
        return (x, cy-depth*np.sqrt(1-(x/width)**2)-cheek(x, z)-raised, z)

    for d in (-1, 1):
        s.oval("ear", "skin", skin, "head", (79*d, -2, 1601), (12, 16, 30))
        s.oval("ear", "skin", LINE, "head", (88*d, -9, 1602), (3, 9, 16))
        for colour, x, z, radius in [(HAIR, [14, 24, 37, 50], [1639, 1643, 1643, 1638], [1, 3, 3, 1]),
                                      (LINE, [19, 28, 36, 45], [1621, 1625, 1626, 1622], [.6, 1.6, 1.5, .6]),
                                      ("#854839", [19, 28, 36, 45], [1620, 1616, 1616, 1621], [.3, 1.2, 1.2, .3])]:
            s.cord("brows", "skin", colour, "head",
                   [on_face(d*i, j, 1) for i, j in zip(x, z)], radius)
        # The lid opening follows the curved cheek. Keep the inner corner
        # and the iris embedded even on a very wide or very narrow head.
        def lens(offset, z, width, depth, lift, fabric, colour):
            a = np.arange(20)*(np.pi/10)
            outline = []
            for amount, radius in [(lift-.9, .89), (lift, 1), (lift+.57, .72), (lift+.7, .23)]:
                xx = 32*d+offset+width*radius*np.sin(a)
                zz = z-depth*radius*np.cos(a)+d*.04*(xx-32*d)
                outline.append(np.column_stack(on_face(xx, zz, amount)))
            s.piece("eyes", fabric, colour, "head", np.array(outline), crease=56)
        lens(0, 1621, 13, 4.8, .84, "skin", "#c4b19a")
        lens(0, 1621, 4.7, 4.6, 1.76, "glass", HAIR)
        lens(-1, 1622, .88, .75, 2.53, "glass", "#fff3db")
        s.oval("nose", "skin", LINE, "head", on_face(9*d, 1579, 0), (3, 2, 1.6), 10)
    for dz, r, col in [(2, 2.7, "#864333"), (-2, 2.5, "#b6604e"), (0, 1.25, LINE)]:
        path = [on_face(x, 1554+dz+.005*x*x, 2.5 if not dz else 1.2) for x in (-21, -13, -4, 0, 4, 13, 21)]
        s.cord("mouth", "skin", col, "head", path, [.6, r*.78, r, r*.88, r, r*.78, .6])


def hat(s):
    s.oval("hair", "twill", HAIR, "head", (0, 42, 1631), (81, 60, 94), 28)
    for d in (-1, 1):
        s.oval("hair", "twill", HAIR, "head", (74*d, -17, 1640), (11, 30, 47))
    cap = rows([(1666, 0, -11, 100, 113), (1682, 0, -9, 98, 113),
                (1740, 0, -8, 86, 100), (1757, 0, -8, 73, 81), (1761, 0, -8, 61, 72)], 36)
    s.piece("crown", "canvas", "#ce872b", "head", cap)
    brim = rows([(1673, 0, -26, 146, 176), (1679, 0, -26, 147, 176),
                 (1682, 0, -26, 140, 170)], 52)
    brim[:, :, 2] += 10*np.sin(np.arange(52)*4*np.pi/52)
    s.piece("visor", "canvas", "#e6a949", "head", brim, crease=48)
    s.piece("ribbon", "twill", "#563a2a", "head",
            rows([(1684, 0, -9, 100, 115), (1703, 0, -9, 97, 112)], 40), crease=54)
