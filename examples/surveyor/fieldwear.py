"""One base outfit. The high visibility outer shell fits the same waist and bends with it."""
import numpy as np

from balance import BADGE, SIDES, curve
from cut import close, panels, rows, section, tint

OCEAN, CUFF = "#255366", "#163745"
INK, LEATHER, SOLE = "#32414e", "#663f31", "#202633"
SKIN = "#995a40"


def trunk(p):
    z = p[:, 2]
    h = curve((z-944)/180)
    c = curve((z-1112)/186)
    return {"hips": 1-h, "spine": h*(1-c), "chest": h*c}


def shirt(s, vest):
    stations = np.array([
        [938, 0, 138, 99], [970, 0, 139, 99], [990, 0, 145, 102], [1013, -1, 151, 106],
        [1036, -4, 139, 102], [1075, -4, 136, 99], [1140, -1, 141, 98], [1206, -3, 151, 105],
        [1264, -12, 161, 113], [1306, -9, 167, 115], [1358, -2, 173, 107],
        [1401, 0, 182, 92], [1423, -1, 154, 82], [1446, -7, 83, 72], [1458, -9, 53, 57],
    ])

    def shell(zs, allowance):
        y, w, h = section(stations, zs)
        p = rows(np.column_stack([zs, zs*0, y, w+allowance, h+allowance]), 96, .88)
        x, y, z = p.transpose(2, 0, 1)
        fold = 1.9*np.cos(z*.093+x*.014)*np.exp(-((z-1050)/88)**2)
        y += np.sign(y)*fold
        return p

    s.piece("shirt", "twill", OCEAN, trunk, shell(np.linspace(938, 1458, 29), 0))
    s.piece("collar", "twill", CUFF, "chest",
            rows([(1445, 0, -9, 85, 78), (1474, 0, -9, 76, 70), (1481, 0, -9, 73, 67),
                  (1485, 0, -9, 68, 64)], 40))
    if not vest:
        return

    # Knit the inner and outer hems together. Every surface shares the torso
    # field, even the narrow strips which span several bone influences.
    zs = np.unique(np.r_[stations[3:-1, 0], 987, 993, 1003, 1024, 1050, 1061, 1064, 1097, 1100,
                         1120, 1165, 1187, 1190, 1223, 1226, 1243, 1284, 1332, 1380, 1391, 1412,
                         1432, 1441, 1444])
    order = np.concatenate([shell(zs, 12), shell(zs[::-1], 7)])
    p = order.reshape(-1, 3)
    f = panels(len(order)+1, 96) % len(p)

    def bands(p):
        x, y, z = p.T
        horizontal = ((1064 <= z) & (z <= 1097)) | ((1190 <= z) & (z <= 1223))
        # Follow actual seam columns instead of cutting a stair-step into the taper.
        meridian = np.abs((np.arange(len(p))+24)%48-24)
        vertical = (meridian >= 8) & (meridian <= 10) & (z >= 1223)
        col = np.where((vertical | horizontal)[:, None], tint("dbe4dd"), tint("f36922"))
        trim = ((abs(x) < 7) & (y < 0)) | (z <= 993) | (z >= 1441)
        return np.where(trim[:, None], tint("413738"), col)

    s.sew("reflector", "vest", "canvas", bands, trunk, p, f, crease=58)

    def face(x, z):
        y, w, h = section(stations, z)
        return y-(h+12)*(1-(abs(x)/(w+12))**(2/.88))**(.88/2)

    for side in (-1, 1):
        # Drape each pocket on the curved cloth, leaving a return into it.
        def pocket(profile, shade):
            pouch = rows([(z, side*65, -depth, width, deep) for z, width, depth, deep in profile], 24, .36)
            pouch[:, :, 1] += face(pouch[:, :, 0], pouch[:, :, 2])
            s.piece("pouch", "canvas", shade, trunk, pouch, crease=52)
        pocket([(1104, 30, 4, 7), (1108, 34, 6, 9), (1165, 34, 6, 9)], "#ae451c")
        pocket([(1147, 30, 15, 4), (1152, 36, 12, 8), (1174, 36, 6, 9)], "#e25e22")
        s.oval("pouch", "fittings", "#bac3cb", trunk, (65*side, face(65, 1159)-18, 1159), (4, 2, 4), 10)
        line = [(4*side, face(4, z)-2.7, z) for z in zs]
        s.cord("vest", "twill", "#483b36", trunk, line, 2)
    s.cord("vest", "fittings", "#b5ada0", trunk,
           [(0, face(0, z)-6, z) for z in (1352, 1368, 1378)], [4.5, 3, 5])
    # A pin fixed to the chest and a card on a limited hinge. Both disappear
    # with the outer garment. The skeleton stays the same for both builds.
    x, y, z = BADGE
    s.cord("vest", "fittings", "#b0aba2", "chest", [(x, face(x, z)+6, z), BADGE], 4)
    s.cord("vest", "twill", CUFF, "badge", [BADGE, (x, y, z-19)], 4)
    s.piece("vest", "canvas", "#fff7e8", "badge",
            rows([(z+i, x, y, w, 2) for i, w in [(-78, 21), (-75, 24), (-10, 24), (-7, 21)]], 16, .3),
            crease=45)
    for height, width, length, colour in [(60, 20, 4, OCEAN), (48, 15, 3, CUFF), (25, 11, 19, "#268897")]:
        s.piece("vest", "canvas", colour, "badge",
                rows([(z-height+i, x, y-2, width, .6) for i in (-length/2, length/2)], 12, .34), crease=45)
    s.a.slot("SafetyVest", groups=["vest", "pouch"])


def pants(s):
    # Each trouser leg ends in a D shape. Join the straight sides at the
    # inseam and match both semicircles to the single seat ring above.
    n = 32
    hip = (876, 0, 7, 176, 117)
    station = [
        (147, 111, 1, 43, 43), (167, 111, 0, 45, 46), (184, 111, 0, 47, 49),
        (193, 111, 1, 58, 60), (201, 111, 2, 63, 64), (215, 110, 5, 59, 62),
        (226, 109, 5, 63, 66), (251, 109, 6, 59, 69),
        (317, 109, 5, 65, 79), (364, 107, -5, 68, 83), (407, 106, -17, 61, 78),
        (444, 104, -29, 58, 73), (463, 103, -33, 64, 73), (487, 102, -41, 62, 72),
        (508, 101, -43, 64, 74), (544, 101, -38, 62, 76), (581, 100, -32, 66, 79),
        (657, 97, -19, 75, 88), (730, 93, -14, 82, 96), (767, 91, -7, 88, 101),
        (793, 91, 0, 89, 107), (812, 91, 2, 89, 111), (833, 91, 4, 89, 114),
        (858, 91, 6, 89, 116), (876, 91, 7, 89, 117),
    ]
    leg = rows(station, n)
    target = rows([hip], n)
    target[:, n//2:, 0] = 0.
    z = leg[:, :, 2]
    leg[:, :, 0] += curve((z-771)/105)*(target[:, :, 0]-leg[:, :, 0])
    leg[:, :, 1] += np.sin(.052*z+.033*leg[:, :, 0])*3*curve((800-z)/65)
    pts, fac = [], []
    for d in SIDES.values():
        p, f = close(leg*(d, 1, 1), (True, False))
        pts.append(p)
        fac.append((f if d > 0 else f[:, ::-1])+(len(pts)-1)*len(p))
    p, f = close(rows([hip, (915, 0, 4, 166, 109), (958, 0, 0, 146, 99),
                       (975, 0, 0, 144, 98)], n), (False, True))
    fac.append(f+sum(map(len, pts)))
    p, remap = np.unique(np.round(np.vstack([*pts, p]), 5), axis=0, return_inverse=True)

    def weights(p):
        x, _, z = p.T
        seat = curve((z-679)/197)
        knee = curve((z-389)/202)
        w = {"hips": seat}
        for side, d in SIDES.items():
            share = (x*d > 0)*(1-seat)
            w[side+"_upper_leg"] = share*knee
            w[side+"_lower_leg"] = share*(1-knee)
        return w

    s.sew("work_trousers", "trousers", "twill", INK, weights, p, remap.ravel()[np.vstack(fac)])
    # Wrap a patch pocket and its folded rule around the outside of the right
    # leg. Sampling the leg field keeps them in place when the pelvis turns.
    def patch(group, colour, sizes):
        surface = rows(sizes, 20, .36)
        x, y, z = surface.transpose(2, 0, 1)
        cx, cy, w, h = section(station, z)
        x -= cx+w*(.45+.55*np.sqrt(1-(y/h)**2))
        y += cy
        s.piece(group, "twill", colour, weights, surface, crease=46)

    patch("pocket", "#263541", [(608, -4, 5, 8, 32), (618, -5, 5, 10, 44),
                               (657, -6, 5, 11, 45), (718, -6, 5, 11, 45)])
    patch("pocket", "#435561", [(711, -8, 5, 11, 46), (723, -8, 5, 11, 46)])
    patch("rule", "#e4ab48", [(706, -6, -11, 7, 13), (772, -6, -11, 7, 13)])
    patch("rule", "#573b28", [(764, -6, -11, 8, 14), (774, -6, -11, 8, 14)])

    s.piece("waist", "hide", SOLE, "hips",
            rows([(942, 0, 1, 157, 106), (946, 0, 1, 160, 109), (978, 0, 1, 154, 107),
                  (982, 0, 1, 150, 104)], n))
    s.piece("waist", "fittings", "#969389", "hips",
            rows([(945, 0, -110, 22, 6), (979, 0, -110, 22, 6)], 14, .29), crease=50)


def boot(s, side, d):
    foot, shin = side+"_foot", side+"_lower_leg"

    def fit(p):
        # Keep long laces clear of the ankle bend by following the instep.
        share = curve((p[:, 2]-44)/138)*curve((p[:, 1]+153)/93)
        return {foot: 1-share, shin: share}

    def shoe(data, col, bone):
        p = rows([(z, 111-y*.087, y, w, h) for z, w, y, h in data], 26, .80)
        p[:, :, 0] *= d
        p[:, :, 2] += 14*curve((-p[:, :, 1]-130)/85)
        s.piece("shoes", "hide", col, bone, p, reverse=d < 0, crease=52)

    shoe([(0, 47, -56, 126), (5, 56, -58, 136), (24, 58, -59, 136), (32, 56, -59, 135)], SOLE, foot)
    shoe([(27, 54, -59, 130), (54, 55, -59, 130), (65, 54, -57, 124), (74, 52, -50, 115),
          (103, 51, -18, 83), (122, 54, 1, 67), (166, 59, 3, 66), (182, 58, 3, 61)], LEATHER, fit)
    shoe([(151, 55, 2, 62), (158, 61, 3, 70), (176, 61, 3, 70), (184, 55, 3, 65)], SOLE, fit)
    # Follow the superellipse at each height and embed the end eyelets.
    for z, w, y, h in [(74, 52, -50, 115), (84, 52, -39, 104), (94, 51, -28, 93),
                       (104, 51, -17, 82), (118, 53, -3, 70), (135, 55, 2, 67)]:
        line = []
        for x in (-31, -21, -10, 0, 10, 21, 31):
            forward = y-h*(1-abs(x/w)**2.5)**.4
            line.append((d*(111-y*.087+x), forward-2, z+14*curve((-forward-130)/85)+1))
        s.cord("laces", "twill", "#d4ae77", fit, line, 2.2)
        for x, off, h in (line[0], line[-1]):
            s.oval("eyeshoe", "fittings", "#97865e", fit, (x, off+3, h), (5, 5, 4), 8)


def arm(s, side, d):
    upper, lower, hand = [side+"_"+joint for joint in ("upper_arm", "lower_arm", "hand")]

    def bend(p):
        wrist = curve((p[:, 2]-844)/87)
        elbow = curve((p[:, 2]-1042)/172)
        return {hand: 1-wrist, lower: wrist*(1-elbow), upper: wrist*elbow}

    def part(group, cloth, col, data, skin=bend):
        if group == "arms":
            # Uniform spacing gives the smooth normals comparable neighbours.
            levels = np.linspace(data[0][0], data[-1][0], 26)
            data = np.column_stack([levels, *section(data, levels)])
        p = rows(data, 24)
        p[:, :, 0] *= d
        s.piece(group, cloth, col, skin, p, reverse=d < 0)

    part("arms", "skin", SKIN, [
        (788, 301, -97, 13, 33), (803, 302, -94, 19, 41), (839, 303, -87, 24, 39),
        (867, 302, -81, 21, 30), (888, 302, -76, 22, 28), (913, 299, -67, 24, 29),
        (973, 291, -45, 31, 36), (1031, 280, -24, 43, 45), (1074, 272, -5, 43, 47),
        (1108, 267, 7, 38, 42), (1129, 265, 13, 37, 43), (1151, 259, 11, 42, 47),
        (1191, 246, 8, 44, 51), (1225, 236, 7, 39, 48)])
    part("sleeves", "twill", OCEAN, [
        (1189, 247, 8, 52, 57), (1221, 237, 8, 53, 61), (1242, 231, 7, 55, 64),
        (1297, 211, 4, 59, 69), (1340, 198, 3, 62, 72), (1392, 178, 1, 65, 73),
        (1417, 165, 1, 54, 65), (1432, 151, 0, 34, 47), (1438, 141, 1, 13, 25)])
    part("sleeves", "twill", CUFF, [(1181, 249, 8, 51, 56), (1186, 248, 8, 56, 60),
         (1210, 240, 8, 58, 64), (1216, 239, 8, 56, 62)])
    for i, length in enumerate((75, 82, 76, 61)):
        y = -125+19*i
        path = [(d*x, y+shift, 804-length*t) for x, shift, t in [
            (301, 0, 0), (303, 0, .21), (301, i-1, .52), (294, i*2-3, .79),
            (285, i*2-3, .96), (282, i*2-3, 1)]]
        s.cord("fingers", "skin", SKIN, hand, path, [9.2, 9, 8.5, 7.8, 6.1, 3.8], 10)
    s.cord("thumb", "skin", SKIN, hand, [(301*d, -99, 850), (294*d, -112, 837),
           (285*d, -130, 819), (275*d, -143, 807), (269*d, -147, 793), (266*d, -146, 786)],
           [9, 17, 15, 11, 10, 6], 12)
