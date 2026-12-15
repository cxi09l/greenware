"""Six metres of open stone balustrade."""
from atelier import Atelier


def geometry():
    s = Atelier()
    s.box("limestone", (0, 0, .107), (6., .443, .214), bevel=.022)
    for i in range(13):
        x = (i-6)*.424
        s.lathe("carrara", [(.119, .214), (.114, .302), (.072, .39),
                            (.132, .581), (.138, .696), (.076, .814), (.123, .924)],
                6, at=(x, 0, 0), caps=False)
    s.box("verde", (0, 0, .986), (6., .324, .124))
    s.box("limestone", (0, 0, 1.118), (6., .469, .14), bevel=.027)
    for side in (-1, 1):
        s.box("limestone", (side*2.854, 0, .7695), (.29, .31, 1.111))
        s.box("gilt", (side*2.854, 0, 1.356), (.29, .448, .062))
    return s


def build(p):
    return geometry().finish("rail", [("parapet", (0, 0, .56), (6., .391, 1.12))])
