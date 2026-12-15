"""A guardian of the tide clock, a bird of prey above a crouching lion's haunches."""
from math import cos, pi, sin

from statuary import Clay, SIDES, Statue, Y, Z

PARAMS = {"detail": "mid"}


def quarters(s):
    body = Clay((-1.39, -1.702, -.172), (1.39, 1.597, 3.597), s.detail(.059, .045, .032))
    # The seat and waist rise in a diagonal to the high, keel-shaped breast.
    body.oval((0, .678, .567), (.551, .682, .568), (-18, 0, 0), .132)
    body.oval((0, .177, .962), (.503, .799, .53), (-32, 0, 0), .119)
    body.oval((0, -.295, 1.488), (.635, .684, .815), (19, 0, 0), .141)
    body.oval((0, -.54, 1.68), (.504, .525, .643), (17, 0, 0), .127)
    body.oval((0, -.441, 2.153), (.442, .499, .719), (14, 0, 0), .117)
    body.oval((0, -.578, 2.609), (.389, .432, .581), (18, 0, 0), .074)
    # Two planes of breast meet at the keel, either side of a long incised furrow.
    for d in SIDES:
        body.oval((.223*d, -.739, 1.468), (.295, .311, .574),
                  (-14, 16*d, 8*d), .096)
        body.limb((.157*d, -.949, 1.72), (.109*d, -.813, 1.082),
                  (.126, .157), (.062, .065), .079)
        body.limb((.374*d, .12, 1.104), (.336*d, .532, .844),
                  (.118, .132), (.111, .131), .099)
        body.oval((.452*d, .033, 1.179), (.071, .368, .082), (-29, 5*d, 0), .071)
        body.oval((.432*d, -.069, 1.292), (.094, .412, .103), (-31, 7*d, 0), .054)
        # The thigh wraps around a compressed haunch, the hock turns back on the plinth.
        body.oval((.518*d, .494, .566), (.377, .65, .463), (-12, -8*d, 6*d), .115)
        body.oval((.667*d, .407, .593), (.243, .526, .279), (-19, 0, 7*d), .081)
        # The hamstring and the edge of the vastus are distinct above the hock.
        body.oval((.721*d, .567, .691), (.166, .387, .184), (23, 27*d, 12*d), .063)
        body.limb((.814*d, .321, .696), (.767*d, .917, .459),
                  (.104, .133), (.067, .098), .059)
        body.limb((.584*d, .143, .891), (.467*d, .56, .929),
                  (.072, .072), (.059, .086), .061)
        body.oval((.612*d, .815, .593), (.194, .326, .273), (35, 12*d, 8*d), .067)
        body.oval((.582*d, .022, .683), (.199, .228, .256), (5, 13*d, -12*d), .092)
        body.limb((.681*d, .199, .523), (.827*d, .846, .159), (.191, .18), (.122, .139), .071)
        body.limb((.82*d, .758, .145), (.764*d, -.055, .127), (.105, .124), (.139, .129), .043)
        body.oval((.765*d, -.094, .112), (.173, .263, .134), k=.044)
        for i in range(3):
            body.oval(((.642+.125*i)*d, -.249+.02*i, .088), (.071, .166, .103), k=.015)

        # Foreleg axes are staggered just enough to show a weight shift in profile.
        offset = .054*d
        elbow = (.539*d, -.42+offset, 1.04)
        wrist = (.434*d, -.886+offset, .303)
        body.oval((.469*d, -.399, 1.566), (.252, .361, .557), (17, -9*d, 0), .114)
        body.limb((.519*d, -.561, 1.681), elbow, (.172, .207), (.146, .148), .064)
        body.oval((.533*d, -.608, 1.255), (.157, .213, .393), (6, -8*d, 0), .091)
        body.limb(elbow, wrist, (.144, .149), (.101, .104), .063)
        body.limb((.515*d, -.663+offset, .92), (.473*d, -.818+offset, .552),
                  (.12, .138), (.089, .079), .041)
        body.limb((.526*d, -.646, 1.722), (.57*d, -.585, 1.106),
                  (.135, .144), (.089, .148), .055)
        body.oval((.591*d, -.529, 1.296), (.152, .174, .381), (19, -5*d, 7*d), .049)
        body.limb((.503*d, -.768+offset, .93), (.467*d, -.971+offset, .354),
                  (.072, .063), (.041, .052), .048)
        body.limb((.643*d, -.499+offset, 1.006), (.524*d, -.847+offset, .392),
                  (.058, .083), (.035, .047), .033)
        body.oval(wrist, (.141, .136, .171), k=.039)
        body.oval((wrist[0], wrist[1]-.081, .142), (.198, .243, .167), (11, 0, 0), .054)
        for j in range(3):
            toe = ((.434+.168*(j-1))*d, wrist[1]-.314+.053*abs(j-1), .079)
            body.limb((wrist[0]+(j-1)*.079*d, wrist[1]-.134, .148),
                      toe, (.083, .085), (.066, .084), .024)
            body.oval((toe[0]-.012*d*(j-1), toe[1]+.067, .095),
                      (.082, .139, .101), (15, 0, d*12*(j-1)), .034)
        # The bony leading arch carries every bank of flight feathers.
        body.oval((.562*d, -.253, 1.945), (.218, .36, .33), (16, -29*d, 0), .074)
        body.oval((.743*d, -.283, 2.117), (.171, .289, .313), (24, 26*d, 6*d), .068)
        body.limb((.503*d, -.49, 1.835), (.834*d, -.343, 2.179), (.211, .201), (.173, .179), .09)
        body.limb((.834*d, -.343, 2.179), (1.032*d, -.32, 2.729), (.152, .155), (.135, .159), .075)
        body.limb((1.027*d, -.318, 2.737), (1.154*d, .097, 3.129), (.136, .151), (.077, .081), .071)
    body.cast(s, ground=True, soften=.365)


def talons(s):
    for d in SIDES:
        for j in (-1, 0, 1):
            x = (.434+.168*j)*d
            y = -1.2+.054*d+.053*abs(j)
            s.stroke([(x, y+.087, .115, 0, 0), (x, y-.005, .136, .059, .069),
                      (x+.027*j*d, y-.105, .134, .036, .039),
                      (x+.037*j*d, y-.154, .069, .023, .029),
                      (x+.034*j*d, y-.162, .008, 0, 0)], Z, rings=6, tone=.87)
        for i in range(5):
            x = (.441+.012*i)*d
            y = -1.004+.054*d+.038*i
            z = .303+i*.076
            a = .091+.006*i
            s.stroke([(x-a-.016, y+.119, z+.057, 0, 0),
                      (x-a, y+.026, z+.034, .043, .024),
                      (x, y-.024, z+.018, .057, .022),
                      (x+a, y+.026, z+.034, .043, .024),
                      (x+a+.016, y+.119, z+.057, 0, 0)], -Y, style="feather", tone=.939+.011*i)
        for i in range(4):
            t = i/3
            x = (.714-.061*t*t)*d
            y = -.673+.329*t
            z = 1.491+.096*t
            s.stroke([((abs(x)-.103)*d, y-.062, z+.273, 0, 0),
                      (x, y, z+.165, .089, .061),
                      (x+.077*d, y+.041, z+.031, .114, .049),
                      (x+.078*d, y+.094, z-.137, .083, .041),
                      (x+.052*d, y+.113, z-.219-.117*t, 0, 0)],
                     (d, -.313, -.059), style="quill", rings=8)
        for j in range(4):
            x = (.639+.277*j/3)*d
            y = -.342+.018*abs(j-1)
            s.stroke([(x, y+.116, .109, 0, 0), (x, y+.038, .136, .033, .044),
                      (x+.007*d, y-.028, .105, .021, .027),
                      (x+.009*d, y-.04, .047, 0, 0)], Z, rings=5, tone=.831)



def wings(s):
    # The tips climb in an open arc. Primaries, secondaries and two ranks
    # of coverts overlap from the flight edge back to the shoulder.
    for d in SIDES:
        for layer, count in enumerate((14, 12, 10, 8)):
            for i in range(count):
                t = (i+.19*(layer % 2))/(count-1+.21*(layer % 2))
                arc = sin(t*pi/2)
                wiggle = .051*sin(i*2.881+.453*layer)
                shoulder = (.58+.47*arc, -.387+.052*t, 1.87+.96*t)
                u = .955-.22*layer+.026*cos(1.427*i+.91*layer)
                x = shoulder[0]
                y = shoulder[1]
                z = shoulder[2]
                # The wing plane leans out of the body, revealing the stepped
                # feather edges from both the central nave and the aisles.
                dx = (.316+.264*arc) * u
                dy = (1.421+.49*arc-.138*t**4+.098*t**7)*u
                dz = (-.578+1.819*t+.363*t**5+.051*cos(4*t))*u
                zoff = layer*.019+.037*sin(1.636*i)
                width = .151-.021*layer+.036*arc
                h = .063-.008*layer
                lift = .115*arc+.022*sin(1.902*i+.52)
                shoulder_pad = .072*layer
                guide = [((x-.132)*d, y-.038, z-.091, 0, 0),
                         ((x+.11*dx+shoulder_pad)*d, y+.054*dy, z+.142*dz+lift, .75*width, h),
                         ((x+.454*dx+shoulder_pad)*d, y+.354*dy, z+.421*dz+lift+zoff, width, h),
                         ((x+.806*dx+shoulder_pad)*d, y+.759*dy, z+.686*dz-.042+zoff, width, h*.83),
                         ((x+.971*dx+shoulder_pad*.73)*d, y+.925*dy, z+.896*dz-.032*u+wiggle, width*.67, h*.52),
                         ((x+dx+.034+shoulder_pad*.56)*d, y+dy+.017*layer, z+dz+wiggle+.021*t, 0, 0)]
                s.stroke(guide, (d, -.65, .08), style="quill", sides=12,
                         rings=10 if layer < 2 else 7, tone=.929+.022*layer+.04*cos(i*2.43))
        # Quilts of smaller coverts turn under the leading joint. They give
        # the reverse side a shingled edge when seen from above the stairs.
        for layer in range(2):
            for i in range(10):
                f = (i+.37*layer)/9.37
                arc = sin(f*pi/2)
                u = .518-.189*layer+.04*cos(i*2.724)
                x = .583+.47*arc
                y = -.389+.052*f
                z = 1.839+.99*f+.058*layer
                dx = (.29+.24*arc)*u
                dy = (1.42+.455*arc)*u
                dz = (-.69+2.099*f)*u
                inset = .123+.059*layer
                w = .149-.023*layer
                s.stroke([((x-.129)*d, y, z-.067, 0, 0),
                          ((x+.071*dx-inset)*d, y+.151*dy, z+.041*dz, .635*w, .055),
                          ((x+.419*dx-inset)*d, y+.465*dy, z+.341*dz, w, .064),
                          ((x+.677*dx-inset)*d, y+.741*dy, z+.637*dz, .886*w, .051),
                          ((x+dx-inset*.8)*d, y+dy, z+dz+.049*cos(i), 0, 0)],
                         (-d, .38, 0), style="quill", rings=7, sides=8,
                         tone=.881+.044*layer+.035*sin(1.9*i))
        # A second rolled edge on the leading bone ends in a high, scrolled joint.
        s.stroke([(.461*d, -.641, 1.477, 0, 0), (.683*d, -.624, 1.893, .141, .096),
                  (.914*d, -.476, 2.237, .119, .114), (1.024*d, -.458, 2.678, .103, .072),
                  (1.101*d, -.293, 2.963, .079, .067), (1.194*d, .15, 3.189, 0, 0)],
                 (d, -1, 0), style="crest", rings=12, sides=16)
        for i in range(8):
            t = i/7
            x = .593+.444*sin(1.48*t)
            z = 1.794+.922*t
            y = -.608+.183*t
            s.stroke([((x-.08)*d, y+.132, z+.086, 0, 0),
                      ((x-.007)*d, y, z+.031, .082, .052),
                      ((x+.126)*d, y+.006, z-.039+.168*t, .109, .057),
                      ((x+.245)*d, y+.128, z-.144+.327*t, .084, .049),
                      ((x+.253)*d, y+.347, z-.241+.429*t, 0, 0)],
                     (d, -.93, .28), style="quill", rings=6, tone=.956+.048*sin(i*2.4))


def ruff(s):
    # The centre of each rank dips to a point at the breastbone. Tips
    # fan to either side of this line and cross the rank below like scales.
    for rank, (z, x, y, length, width, count) in enumerate((
            (1.878, .612, .637, .465, .144, 13), (2.029, .573, .601, .458, .144, 12),
            (2.143, .543, .552, .484, .143, 13), (2.352, .496, .522, .487, .142, 12),
            (2.544, .453, .489, .437, .129, 11), (2.71, .419, .453, .374, .121, 10),
            (2.854, .358, .403, .339, .111, 9))):
        for i in range(count):
            a = -1.98 + 3.96*i/(count-1)
            dx, dy = sin(a), -cos(a)
            u, v = x*dx, -.467+y*dy
            tension = abs(dx)**1.72
            z0 = z+(.234-.014*rank)*tension+.031*cos(i*1.91+rank)
            w = width*(1+.078*cos(i*1.6))
            l = length*(.982+.055*sin(rank+2.42*i)-.179*tension)
            s.stroke([(.726*u, v-.121*dy, z0+.136, 0, 0),
                      (u, v, z0, .737*w, .059),
                      (1.021*u+.041*dx, v+.072*dy, z0-.37*l, w, .072),
                      (1.136*u, v+.094*dy, z0-.72*l, .761*w, .047),
                      (1.172*u, v+.066*dy-.061*tension, z0-l, 0, 0)],
                     (dx, dy, .191), style="quill", rings=6,
                     tone=.902+.051*sin(i*3.17+rank*.98)+.012*rank)

    # A succession of broader swept leaves, first across the nape, then
    # over the shoulders. Their roots run under the crown of the head.
    for rank in range(4):
        count = 12-rank
        for i in range(count):
            a = -1.49 + 2.98*i/(count-1)
            dx, dy = sin(a), cos(a)
            u = (.458-.043*rank)*dx
            v = -.461-.068*rank+(.492-.022*rank)*dy
            z = 2.1+.296*rank+.107*abs(dx)
            l = .619-.037*rank+.04*sin(i*1.92+rank*.67)
            s.stroke([(.711*u, v-.133*dy, z+.197, 0, 0),
                      (u, v, z, .104, .061),
                      (1.119*u, v+.144*dy, z-.34*l, .139, .082),
                      (1.245*u, v+.196*dy, z-.68*l, .094, .061),
                      (1.417*u, v+.164*dy+.049, z-l, 0, 0)],
                     (dx, dy, .149), style="quill", rings=7,
                     tone=.94+.043*sin(i*1.34+rank))


def profile(s):
    skull = Clay((-.643, -1.439, 2.132), (.643, .073, 3.56), s.detail(.026, .019, .0145))
    skull.oval((0, -.694, 2.951), (.371, .441, .361), (20, 0, 0), .057)
    skull.oval((0, -.841, 2.927), (.327, .379, .26), (9, 0, 0), .049)
    skull.oval((0, -.562, 2.692), (.348, .352, .406), (11, 0, 0), .058)
    for d in SIDES:
        skull.oval((.226*d, -.963, 2.887), (.077, .154, .094), (16, 0, -25*d), .051)
        skull.oval((.258*d, -.986, 3.021), (.119, .153, .119), (0, 0, 33*d), .029, True)
        skull.oval((.207*d, -.946, 3.117), (.142, .237, .083), (21, 7*d, -25*d), .039)
        skull.oval((.243*d, -.796, 3.169), (.113, .207, .068), (19, 31*d, -23*d), .032)
    skull.cast(s)

    # The nostril is milled into the cere. A tapering edge turns through
    # ninety degrees at the hook, leaving a full lip below the incised gape.
    bill = Clay((-.32, -1.741, 2.607), (.32, -.899, 3.36), s.detail(.016, .0118, .0087))
    bill.oval((0, -1.159, 3.008), (.192, .229, .139), (4, 0, 0), .021, exponent=2.53)
    bill.oval((0, -1.333, 3.014), (.142, .196, .133), (2, 0, 0), .032)
    bill.limb((0, -1.391, 3.034), (0, -1.501, 3.015), (.125, .119), (.089, .091), .023)
    bill.limb((0, -1.482, 3.024), (0, -1.574, 2.946), (.099, .099), (.051, .066), .03)
    bill.limb((0, -1.565, 2.977), (0, -1.587, 2.877), (.061, .071), (.034, .039), .016)
    bill.limb((0, -1.582, 2.899), (0, -1.551, 2.795), (.027, .047), (.009, .011), .019)
    bill.limb((0, -1.094, 3.139), (0, -1.396, 3.123), (.076, .035), (.027, .022), .03)
    for d in SIDES:
        bill.oval((.174*d, -1.226, 3.048), (.052, .069, .037), (21, -17*d, -14*d), .011, True)
    bill.cast(s, tone=.989)
    s.stroke([(0, -.966, 2.854, 0, 0), (0, -1.123, 2.831, .187, .088),
              (0, -1.286, 2.855, .139, .065), (0, -1.432, 2.91, .087, .033),
              (0, -1.516, 2.956, 0, 0)], Z, rings=9, sides=12, tone=.863)
    for d in SIDES:
        s.boss((.121*d, -1.223, 3.045), (.017, .038, .024), (21, -17*d, -14*d), tone=.155)
        s.stroke([(.149*d, -1.006, 2.898, 0, 0),
                  (.161*d, -1.114, 2.898, .011, .012),
                  (.147*d, -1.212, 2.897, .013, .012),
                  (.116*d, -1.304, 2.909, .009, .009),
                  (.073*d, -1.451, 2.945, 0, 0)], (d, 0, 0), tone=.397, rings=8)
        s.boss((.234*d, -.968, 3.017), (.089, .112, .089), (0, 0, 31*d), tone=.889)
        s.boss((.291*d, -1.042, 3.022), (.056, .029, .059), (1, 0, 34*d), tone=.56)
        s.boss((.295*d, -1.063, 3.022), (.029, .018, .03), (0, 0, 34*d), tone=.136)
        s.stroke([(.184*d, -1.109, 3.012, 0, 0),
                  (.239*d, -1.095, 3.046, .015, .021),
                  (.298*d, -1.048, 3.072, .018, .021),
                  (.327*d, -.984, 3.066, .012, .018),
                  (.34*d, -.882, 3.051, 0, 0)], (d, -.71, .26), rings=7, tone=.951)
        s.stroke([(.143*d, -1.139, 3.005, 0, 0), (.194*d, -1.118, 3.055, .057, .06),
                  (.31*d, -1.016, 3.117, .063, .055), (.372*d, -.773, 3.189, .051, .061),
                  (.382*d, -.494, 3.235, 0, 0)], (d, -1, .3), style="crest", rings=10, sides=14)
        s.stroke([(.154*d, -1.101, 3.013, 0, 0), (.217*d, -1.069, 2.969, .022, .032),
                  (.296*d, -1.016, 2.952, .021, .024), (.327*d, -.953, 2.976, .021, .031),
                  (.358*d, -.842, 3.069, 0, 0)], (d, -.87, .11), rings=7)
        # Swept ears and the lower barbs behind the bony brow.
        s.stroke([(.186*d, -.84, 3.03, 0, 0), (.261*d, -.742, 3.19, .119, .109),
                  (.331*d, -.53, 3.339, .116, .075), (.377*d, -.331, 3.403, .072, .057),
                  (.409*d, -.167, 3.618, 0, 0)], (d, -1, 1), style="crest", rings=10, sides=16)
        for j in range(5):
            z = 2.768+.091*j
            s.stroke([(.187*d, -1.043, z+.062, 0, 0), (.308*d, -.924, z+.011, .069, .062),
                      (.401*d, -.758, z-.078, .097, .068),
                      (.433*d, -.561, z-.129+.024*j, .073, .049),
                      (.396*d, -.247, z-.248+.073*j, 0, 0)],
                     (d, -.448, .214), style="quill", rings=8, sides=12)
        for j in range(5):
            z = 2.805+.076*j
            s.stroke([(.17*d, -1.037, z+.064, 0, 0),
                      (.278*d, -.995, z+.015, .05, .054),
                      (.353*d, -.89, z-.028, .069, .044),
                      (.423*d, -.777, z-.102+.009*j, .049, .028),
                      (.457*d, -.651, z-.173+.017*j, 0, 0)],
                     (d, -.638, .149), style="quill", rings=7, sides=8, tone=.958)
    for i in range(-3, 4):
        x = i*.077
        z = 3.343-1.131*x*x
        s.stroke([(x*.537, -1.146, 3.104, 0, 0), (x*.88, -.896, z-.092, .077, .063),
                  (x, -.691, z, .091, .078), (x*1.14, -.476, z+.047, .076, .051),
                  (x*1.32, -.207, z+.106+.041*cos(2.15*i), 0, 0)],
                 Z, style="crest", rings=9, sides=12)
    for i in range(-4, 5):
        x = i*.074
        z = 3.322-1.157*x*x
        s.stroke([(x*.693, -.801, z-.128, 0, 0), (x, -.573, z-.039, .079, .052),
                  (x*1.13, -.365, z-.062, .118, .081),
                  (x*1.182, -.178, z-.18, .086, .059),
                  (x*1.252, -.104, z-.41+.037*cos(1.3*i), 0, 0)],
                 (x*2, .663, .721), style="quill", rings=8, sides=8)


def tail(s):
    # The long tail rises off the plinth and curls inward like a volute.
    s.stroke([(0, 1.036, .628, 0, 0), (-.259, 1.352, .452, .082, .078),
              (-.559, 1.413, .184, .069, .068), (-.927, 1.336, .094, .072, .069),
              (-1.143, 1.238, .327, .064, .066), (-1.208, 1.239, .678, .056, .057),
              (-1.257, 1.279, 1.029, .041, .043), (-1.338, 1.312, 1.392, .037, .032),
              (-1.462, 1.336, 1.633, .031, .031), (-1.601, 1.341, 1.782, 0, 0)],
             Y, rings=24, sides=10, rest=True)
    for j in range(-1, 2):
        s.stroke([(-1.407, 1.321, 1.506, 0, 0),
                  (-1.512, 1.329+j*.026, 1.639+j*.021, .046, .031),
                  (-1.611, 1.307+j*.051, 1.796+j*.031, .082, .046),
                  (-1.543, 1.224+j*.063, 1.971+j*.044, .07, .049),
                  (-1.392, 1.121+j*.043, 1.983+j*.039, .067, .042),
                  (-1.314+j*.032, 1.054+j*.026, 1.854+j*.038, 0, 0)],
                 -Y, style="crest", rings=13, sides=12)


def geometry(detail="mid"):
    return Statue(detail, "bronze").carve(quarters, talons, wings, ruff, profile, tail)


def build(p):
    return geometry(p.detail).finish_casting("griffin")
