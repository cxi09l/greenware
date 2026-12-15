"""Twin bronze mooring heads on a bolted stone shoe."""
from atelier import Atelier


def geometry():
    s = Atelier()
    s.box("limestone", (0, 0, .13), (2.30, 1.26, .26), clip=.207, bevel=.052)
    s.box("bronze", (0, 0, .311), (2.018, 1.026, .102), clip=.163, bevel=.024)
    for side in (-1, 1):
        p = s.local((side*.43, 0, .36))
        p.lathe("bronze", [(.357, 0), (.349, .132), (.264, .205), (.242, .546),
                          (.276, .686), (.359, .736), (.362, .829), (.331, .865)], 12)
        p.lathe("gilt", [(.252, .386), (.255, .46)], 12)
        for t in (-1, 1):
            s.lathe("gilt", [(.078, .361), (.062, .428)], 6,
                    at=(.817*side, .361*t, 0))
    return s


def build(p):
    return geometry().finish("mooring", [("foot", (0, 0, .566), (2.3, 1.26, 1.132))])
