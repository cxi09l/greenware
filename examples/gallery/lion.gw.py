"""The west terrace lion, composed in repose for carving from one block of Carrara."""
from math import cos, sin

import numpy as np

from statuary import Clay, SIDES, Statue, Y, Z, normals, rings_closed, spline

PARAMS = {"detail": "mid"}


def torso(s):
    stone = Clay((-1.41, -2.29, -.163), (1.41, 2.29, 2.79), s.detail(.059, .043, .032))
    # Pelvis, abdominal wall, ribcage, breast and the heavy ruff beneath the mane.
    stone.oval((0, 1.30, .55), (.70, .72, .51), (6, 0, 0), .15)
    stone.oval((0, .53, .51), (.63, 1.05, .49), (-7, 0, 0), .16)
    stone.oval((0, -.09, .65), (.735, .93, .715), (-17, 0, 0), .15)
    stone.oval((0, -.51, .81), (.655, .61, .785), (-13, 0, 0), .15)
    stone.oval((0, -.52, 1.29), (.755, .716, .97), (16, 0, 0), .13)
    stone.oval((0, -.715, 1.77), (.77, .683, .792), (12, 0, 0), .14)
    for side in SIDES:
        # The thigh folds close to the chest. The ankle turns back along the pedestal.
        stone.oval((.695*side, 1.081, .545), (.391, .74, .482), (21, 0, -8*side), .09)
        stone.oval((.87*side, .988, .572), (.223, .572, .315), (25, 0, -12*side), .095)
        stone.limb((.91*side, .635, .25), (.82*side, 1.57, .162), (.18, .18), (.15, .136), .075)
        stone.oval((.981*side, .526, .127), (.186, .312, .143), (0, 0, 13*side), .047)
        for j in range(3):
            stone.oval(((.89+.108*j)*side, .311-.015*j, .094), (.064, .156, .104), k=.02)

        # Scapular ridge, triceps, elbow and long weight-bearing forearm.
        elbow = (.699*side, -.412+.045*side, .23)
        wrist = (.493*side, -1.431+.071*side, .173)
        stone.oval((.574*side, -.315, .936), (.282, .513, .616), (22, -9*side, 0), .117)
        stone.limb((.585*side, -.602, .889), elbow, (.246, .281), (.192, .191), .097)
        stone.oval((.663*side, -.674, .627), (.205, .247, .389), (14, -11*side, 0), .068)
        stone.limb(elbow, wrist, (.216, .21), (.144, .157), .079)
        stone.limb((.671*side, -.687, .314), (.508*side, -1.353, .234),
                   (.213, .182), (.135, .093), .064)
        stone.oval(((wrist[0]+.035*side), wrist[1]-.192, .136),
                   (.255, .268, .165), (3, 0, side*3), .081, exponent=2.55)
        for j in range(4):
            k = (j-1.5)*.138
            toe = ((.533+k)*side, wrist[1]-.389+.89*k*k, .099)
            stone.oval(toe, (.077, .203-.32*k*k, .128-.24*k*k),
                       (5, 0, 13*k*side), .019, exponent=2.43)
            if s.mid or s.master:
                # Tendon planes disappear into the knuckles.
                stone.limb((wrist[0]+k*.31*side, wrist[1]+.111, .275),
                           (toe[0], toe[1]+.082, .174), (.042, .035), (.056, .043), .033)
                stone.oval((toe[0], toe[1]+.018, .176), (.069, .119, .075), (12, 0, 0), .028)
        stone.oval((.735*side, -.39, .646), (.165, .343, .439), (12, -5*side, 0), .068)
        stone.oval((.75*side, -.612, .342), (.181, .387, .131), (11, -8*side, -9*side), .062)
        stone.limb((.759*side, -.659, .355), (.584*side, -1.416, .249),
                   (.142, .113), (.064, .062), .04)
        stone.limb((.683*side, -.812, .424), (.481*side, -1.568, .29),
                   (.068, .063), (.057, .048), .042)
        stone.oval((.742*side, -.864, .144), (.156, .343, .168), (7, -5*side, -16*side), .037)
        stone.oval((.77*side, .901, .711), (.293, .473, .317), (36, 9*side, -18*side), .079)
        stone.limb((.837*side, .682, .356), (.755*side, 1.34, .751),
                   (.116, .102), (.126, .103), .07)
        stone.oval((.596*side, 1.652, .477), (.237, .275, .374), (44, 4*side, -10*side), .086)
    stone.cast(s, ground=True)


def paws(s):
    for d in SIDES:
        for i in range(4):
            a = (i-1.5)*.138
            x, y = (.533+a)*d, -1.82+.071*d+.89*a*a
            s.stroke([(x, y-.07, .15, 0, 0), (x, y-.138, .156, .034, .024),
                      (x+.014*d*a, y-.178, .134, .023, .018),
                      (x+.021*d*a, y-.192, .093, .013, .015),
                      (x+.031*d*a, y-.186, .054, 0, 0)], Z, rings=6, tone=.879)


def follicles():
    # A shallow fan of three staggered rows on each whisker pad. The upper
    # row is shorter near the nose and drives obliquely towards the temple.
    for i, count in enumerate((5, 5, 4)):
        for j in range(count):
            x = .077+.017*i+.049*j+.009*cos(i*1.73+j*5.)
            z = 1.677+.038*i+.24*x-1.164*x*x+.006*cos(2.47*j+.331*i)
            yield x, z


class FaceFinish:
    """The lips, lid margin and drill marks keep some shade in open light."""

    def __init__(self, statue):
        self.statue = statue

    def relief(self, p, f, n, shade):
        x, y, z = p.T
        x = abs(x)
        def stain(where, amount):
            shade[:] *= 1.-amount*np.clip(where, 0., 1.)

        muzzle = np.clip((-y-1.623)*12., 0., 1.)
        for a, b in follicles():
            width = .009+.018*a
            stain(np.exp(-((x-a)/width)**2-((z-b)/.009)**2)*muzzle, .333)
        # Lower eyeline, cheek groove and shadowed outer rim of the nostril.
        tear = np.exp(-((x-.151-.206*(2.058-z))/.022)**2
                      -((z-2.01)/.084)**2-((y+1.562)/.094)**2)
        stain(tear, .47)
        u, upper, lower = aperture(x)
        rim = np.minimum(abs(z-upper), abs(z-lower))
        stain(np.exp(-(rim/.011)**2-(u/1.22)**4-((y+1.484)/.139)**2), .252)
        seam = lip_height(x, y)
        stain(np.exp(-((z-seam)/.024)**2)*np.clip((.406-x)*25, 0., 1.)
              *np.clip((-y-1.471)*10, 0., 1.), .488)
        stain(np.exp(-((x-.146)/.072)**2-((z-1.842-.34*(x-.143))/.038)**2
                     -((y+1.938)/.071)**2), .439)
        stain(np.exp(-((x/.227)**6)-((y+2.011)/.074)**2-((z-1.871)/.113)**4), .173)
        stain(np.exp(-(x/.023)**2-((z-1.705)/.088)**2-((y+1.953)/.061)**2), .441)
        self.statue.relief(p, f, n, shade)


def lip_height(x, y):
    # The upper lip parts just below the philtrum. Each pad hangs over the
    # jaw before the two edges come together again under the cheekbone.
    return (1.573+.028*np.exp(-x*x/.0046)-.068*(x/.361)**2
            -.118*np.maximum(0., y+1.813)+.013*np.exp(-((x-.207)/.079)**2))


def aperture(x):
    """Upper and lower arcs meet in an upward turn towards the temple."""
    u = (x-.265)/.117
    centre = 2.081+.021*u-.004*u*u
    return u, centre+.032*(1-u*u)*(1+.291*u), centre-.043*(1-u*u)*(1-.13*u)


def socket(face):
    # Join each eyelid to the surrounding plane before cutting the opening.
    # Leave extra stone on the upper rim to shade the globe at midday.
    f, (x, y, z) = face._patch((0., -1.492, 2.089), (.498, .251, .227))
    u, upper, lower = aperture(abs(x))
    y, z = y-1.492, z+2.089
    front = -1.564+.049*u+.057*u*u
    edge = (abs(u)-1.17)*.117
    for distance, h, setback in ((z-upper, .041, 0.), (lower-z, .036, .016)):
        layer = np.maximum(np.maximum(y+1.363, front+setback-y+.8*abs(distance-h*.34)),
                           np.maximum(edge, abs(distance-.007)-h))
        face._add(f, layer, .034, False)
    # Let the inner canthus taper against the bridge of the nose.
    depth = 1.389+.137*np.maximum(0., -u)**1.73
    pupil = np.maximum(np.maximum(z-upper, lower-z), y+depth)
    face._add(f, pupil, .018, True)
    for k, gate in ((.04, z-upper), (.032, lower-z)):
        f[:] += .006*np.exp(-((gate-k)/.017)**2-(u/1.17)**4-((y-front)/.055)**2)


def eyes(s):
    # A small concave pupil catches the sky in its lower edge. The iris has
    # one engraved ring, darker where it turns back under the upper lid.
    for d in SIDES:
        centre = np.array((.27*d, -1.424, 2.081))
        eye = Clay((-.175, -.169, -.154), (.175, .167, .156), s.detail(.012, .0083, .006))
        eye.oval((0., 0., 0.), (.139, .119, .094), (0, -6*d, 16*d))
        eye.oval((.002*d, -.126, -.002), (.023, .026, .024), k=.002, cut=True)
        x, y, z = np.ix_(*eye.grid)
        ring = np.sqrt((x-.002*d)**2+(z+.002)**2)
        eye.field += .0028*np.exp(-((ring-.047)/.005)**2)*np.clip(-y*12, 0., 1.)

        class Incision:
            def relief(self, p, f, n, shade):
                r = np.hypot(p[:, 0]-.002*d, p[:, 2]+.002)
                rim = .216*np.exp(-((r-.046)/.005)**2)
                pupil = 1./(1.+np.exp((r-.022)/.0027))
                iris = 1./(1.+np.exp((r-.046)/.003))
                shade *= .888-rim-.159*iris-.558*pupil
                s.relief(p+centre, f, n, shade)

        eye.cast(Incision(), soften=.27)


def head(s):
    face = Clay((-.835, -2.142, 1.041), (.835, -.275, 2.726), s.detail(.0228, .0146, .0117))
    # The forehead continues on a broad, almost straight slope to the cranium.
    face.oval((0, -1.076, 1.998), (.559, .467, .506), (19, 0, 0), .091)
    face.oval((0, -1.273, 2.174), (.419, .24, .238), (24, 0, 0), .084)
    face.limb((0, -1.38, 2.246), (0, -1.798, 1.894), (.176, .113), (.163, .137), .079)
    face.oval((0, -1.626, 1.988), (.164, .322, .144), (34, 0, 0), .042, exponent=2.77)
    face.oval((0, -1.327, 1.723), (.419, .357, .371), (-28, 0, 0), .079)
    # The chin narrows towards the throat below a short lower lip.
    face.oval((0, -1.593, 1.438), (.276, .275, .158), (-13, 0, 0), .059, exponent=2.35)
    face.oval((0, -1.729, 1.482), (.212, .163, .122), (-9, 0, 0), .049, exponent=2.37)
    face.oval((0, -1.837, 1.537), (.178, .068, .065), (-16, 0, 0), .021)
    for d in SIDES:
        # A turned rim and a hollow concha, above the temporal arch.
        face.oval((.532*d, -1.173, 2.331), (.187, .139, .191), (8, 28*d, 34*d), .043)
        face.oval((.578*d, -1.257, 2.344), (.113, .106, .119), (15, 25*d, 34*d), .022, True)
        face.oval((.452*d, -1.243, 2.129), (.108, .177, .104), (8, 6*d, 21*d), .041)
        # Broad malar ridge with a distinct lower edge. There is a step
        # between the plane of the cheek and the full pad of the muzzle.
        face.oval((.397*d, -1.256, 1.953), (.209, .243, .247), (-14, 28*d, 18*d), .057)
        face.oval((.355*d, -1.428, 1.953), (.207, .13, .099),
                  (-21, -19*d, 18*d), .049, exponent=2.32)
        face.oval((.406*d, -1.293, 1.757), (.17, .18, .211), (-7, 17*d, 0), .062)
        face.oval((.381*d, -1.416, 1.863), (.171, .094, .091), (9, -21*d, 18*d), .059)
        face.oval((.194*d, -1.664, 1.782), (.177, .254, .197), (31, 22*d, 26*d), .067)
        face.oval((.171*d, -1.716, 1.714), (.195, .259, .172),
                  (13, 21*d, 27*d), .044, exponent=2.63)
        face.oval((.103*d, -1.807, 1.704), (.114, .18, .123), (3, 12*d, 21*d), .037)
        face.oval((.271*d, -1.581, 1.636), (.127, .225, .148),
                  (26, 21*d, 28*d), .035, exponent=2.3)
        face.oval((.153*d, -1.617, 1.467), (.133, .17, .121), (-8, 17*d, 19*d), .051)
        # Cut the socket and carry the brow down into its inner corner.
        face.oval((.255*d, -1.433, 2.211), (.216, .131, .098), (-2, -13*d, 18*d), .044)
        face.oval((.369*d, -1.369, 2.188), (.137, .124, .084), (2, 19*d, 36*d), .033)
        face.oval((.159*d, -1.514, 2.173), (.115, .119, .069), (12, -15*d, 17*d), .038)
        face.oval((.268*d, -1.438, 2.007), (.149, .092, .059), (3, -15*d, 35*d), .034)
        face.limb((.147*d, -1.573, 2.049), (.196*d, -1.613, 1.929),
                  (.015, .023), (.031, .035), .014, True)
        face.oval((.397*d, -1.458, 1.812), (.092, .089, .163), (-21, -13*d, 18*d), .061)
        face.oval((.097*d, -1.445, 2.259), (.072, .069, .132), (28, 19*d, 17*d), .037)
        for i in range(3):
            z = 2.181+.051*i
            face.limb(((.064+.042*i)*d, -1.569+.044*i, z-.026),
                      ((.218+.064*i)*d, -1.471+.052*i, z+.067),
                      (.044, .041), (.032, .026), .021)
        face.limb((.253*d, -1.494, 1.959), (.473*d, -1.417, 2.037),
                  (.067, .073), (.049, .069), .033)
        # The fat pad beneath the lid blends into the side of the nose.
        face.oval((.181*d, -1.495, 1.999), (.084, .078, .052),
                  (17, -19*d, 18*d), .022)
    # The leading edge of the cheekbone carries shallow flutes that break
    # towards the mane, leaving a small pucker at each end of the lip.
    f, (x, y, z) = face._patch((0., -1.449, 1.86), (.641, .251, .274))
    v = abs(x)-.397
    mask = np.exp(-(v/.158)**2-(y/.134)**2-(z/.149)**2)
    cut = z-.043-.31*v-.021*np.sin(v*14)
    f[:] += mask*(.033*np.exp(-(cut/.033)**2)+.008*np.sin(cut*102-34*v+12*y))
    f, (x, y, z) = face._patch((0., -1.452, 2.294), (.361, .271, .232))
    f[:] += .013*np.exp(-(x/.038)**2-(z/.103)**2)
    f[:] += .0044*np.sin(131*abs(x)-39*z+1.4*np.cos(27*z))*np.exp(-(x/.214)**2-(z/.162)**2)
    # A triangular nasal plane, rolled wings and undercut nares.
    face.oval((0, -1.904, 1.883), (.189, .128, .093), (-14, 0, 0), .031, exponent=2.91)
    face.oval((0, -1.945, 1.827), (.098, .091, .098), (-16, 0, 0), .019, exponent=2.49)
    for d in SIDES:
        face.oval((.148*d, -1.904, 1.87), (.079, .094, .074), (-9, -19*d, 24*d), .026)
        face.oval((.104*d, -1.952, 1.847), (.094, .073, .068), (-6, -33*d, 23*d), .014)
        face.oval((.142*d, -1.985, 1.846), (.071, .069, .028), (-23, -31*d, 23*d), .012, True)
        face.oval((.176*d, -1.955, 1.867), (.039, .049, .034), (-11, -32*d, 28*d), .014, True)
        face.oval((.117*d, -1.959, 1.926), (.098, .057, .025), (-8, -13*d, 22*d), .021)
    # Recess the mouth, then separate the two halves of the lip.
    f, (x, y, z) = face._patch((0, -1.789, 1.53), (.51, .362, .201))
    seam = lip_height(abs(x), y-1.789)
    depth = np.maximum(y-.162-.079*np.exp(-23*x*x), abs(x)-.369)
    opening = max(.009, .748*face.step)+.003*np.exp(-66*x*x)
    face._add(f, np.maximum(abs(z+1.53-seam)-opening, depth), .021, True)
    face.oval((0, -1.974, 1.697), (.018, .078, .083), (-7, 0, 0), .011, True)
    for d in SIDES:
        for px, pz in follicles():
            # Find the front crossing so the gouge follows the sloping pad.
            i = np.abs(face.grid[0]-d*px).argmin()
            k = np.abs(face.grid[2]-pz).argmin()
            values = face.field[i, :, k]
            j = np.argmax(values < 0)
            py = face.grid[1][j-1]+face.step*values[j-1]/(values[j-1]-values[j])
            face.oval((d*px, py-.006, pz), (.013, .016, .011),
                      (4, 16*d, 61*px*d), .005, True)
    socket(face)
    face.cast(FaceFinish(s), soften=.337)
    eyes(s)
    for d in SIDES:
        # Inner helix above the ear, ending in the leading lock of the mane.
        s.stroke([(.401*d, -1.193, 2.251, 0, 0), (.49*d, -1.279, 2.413, .034, .034),
                  (.611*d, -1.224, 2.448, .042, .035), (.684*d, -1.126, 2.358, .029, .031),
                  (.61*d, -1.111, 2.22, 0, 0)], -Y, rings=10, sides=10)
        s.stroke([(.471*d, -1.251, 2.26, 0, 0), (.522*d, -1.223, 2.321, .026, .024),
                  (.608*d, -1.167, 2.366, .029, .021),
                  (.668*d, -1.114, 2.363, 0, 0)], -Y, rings=6)


def tufts(s):
    # Downward-pointing locks in the chin step back towards the throat.
    for i in range(-3, 4):
        x = .051*i
        y = -1.851+1.84*x*x
        z = 1.507-.021*cos(1.71*i)
        s.stroke([(x*.76, y+.079, z+.023, 0, 0),
                  (x*.86, y+.012, z-.014, .053, .032),
                  (x, y-.011, z-.083, .059, .028),
                  (x*1.08-.009, y+.039, z-.137, .044, .031),
                  (x*1.131+.019, y+.121, z-.201, .03, .024),
                  (x*1.035+.029, y+.21, z-.235+.019*sin(4.46*i), 0, 0)],
                 -Y, style="crest", rings=8, sides=12)
    for d in SIDES:
        # Narrow splaying locks tie the crown into the plane of the forehead.
        for i in range(3):
            y = -1.327+.011*i
            x = .11+i*.091
            s.stroke([(x*.41*d, y+.061, 2.234, 0, 0),
                      (x*.69*d, y-.059, 2.317-.028*i, .052, .041),
                      (x*d, y-.047, 2.409-.031*i, .075, .067),
                      ((x+.053)*d, y+.016, 2.503-.043*i, .062, .061),
                      ((x+.146)*d, y+.184, 2.553-.06*i, 0, 0)],
                     (.2*d, -1., .617), style="crest", rings=8, sides=12)
        # A smaller turned wave under the cheekbone.
        for i in range(3):
            x = .427 + .048*i
            y = -1.381 + .025*i
            z = 1.949 - .028*i
            s.stroke([((x-.104)*d, y+.02, z+.123, 0, 0),
                      (x*d, y-.036, z+.014, .071, .058),
                      ((x+.067)*d, y-.043, z-.11, .08, .079),
                      ((x+.068)*d, y-.079, z-.223, .069, .062),
                      ((x+.033)*d, y-.046, z-.336, .051, .037),
                      ((x+.085)*d, y+.032, z-.489+.031*i, 0, 0)],
                     (.57*d, -1., .013), style="crest", rings=9, sides=12)


def mantle(s):
    # The mane falls like a single mass from the temples over both shoulders.
    # Successive elliptical sections run from beneath the face back to the withers.
    n, m = s.detail((34, 108), (44, 152), (60, 200))
    path = [(-1.36, 1.74, 0, 0), (-1.345, 1.67, .28, .38),
            (-1.316, 1.59, .566, .731), (-1.238, 1.579, .676, .891),
            (-1.11, 1.598, .784, 1.012), (-.89, 1.618, .884, 1.065),
            (-.642, 1.591, .956, 1.05), (-.31, 1.519, .966, .97),
            (-.111, 1.438, .94, .874), (.102, 1.322, .842, .763),
            (.313, 1.202, .672, .615), (.482, 1.112, .46, .434),
            (.575, 1.007, .193, .208), (.592, .931, .0, .0)]
    guide = spline(path, n+2, True)
    y, z, rx, rz = guide[1:-1].T[:, :, None]
    t = np.linspace(0, 1, n+2)[1:-1, None]
    sn, cs = np.sin, np.cos
    phi = np.arange(m)[None] * 2*np.pi/m
    sweep = .34*sn(4*t-.96) + .124*sn(12*t-2.26) + .077*sn(16*t+phi)
    a = phi + sweep * sn(phi) + .035*sn(14*t+2*phi)
    # Offset deep channels along the length of each fold. They vary in width
    # and dissolve mid-lock, giving way to new crests as the shoulder turns.
    q = 10*phi + .75*sn(3*phi+.1) + .32*sn(phi*7-.22) + .17*cs(17*t+phi*4)
    w = .5+.5*sn(11*t+5*phi)
    sharp = np.exp(-(2.1+3*w)*sn(q)**2)
    groove = sharp*(.48+.52*w)
    under = np.exp(-3.2*cs(q+.55)**2)*(.5-.5*sn(5*phi+13*t))**3
    drift = .05*sn(6*a+9*t) + .044*cs(3*a-8*t) + .032*cs(5*a-13*t)
    r = 1 + np.minimum(1., 12*t*(1-t)) * (.025 + drift - .122*groove - .049*under)
    xyz = np.stack((sn(a)*r*rx, np.broadcast_to(y, a.shape), z + cs(a)*r*rz), axis=-1)
    profile = np.vstack(((0, path[0][0], path[0][1]), xyz.reshape(-1, 3), (0, path[-1][0], path[-1][1])))
    f = rings_closed(n, m)
    shade = 1-.43*groove-.21*under
    nrm = normals(profile, f)
    nrm[0], nrm[-1] = -Y, Y
    s.relief(profile, f, nrm, np.r_[.8, shade.ravel(), .83])


def mane(s):
    # A chisel changes direction at the crown and again where the locks
    # spill over the shoulder. Leave short facets between the longer waves.
    for d in SIDES:
        def lock(axis, width, path, rings=12, tip=0.):
            # The two sides of the block take slightly different cuts.
            strokes = []
            for i, (x, y, z, w) in enumerate(path):
                t = i/(len(path)-1)
                drift = d*.019*sin(9*t+3.83*path[2][1]+.423*d)*w
                h = width*w
                strokes.append(((x+drift)*d, y+.55*drift, z+tip*d*t, h, .823*h))
            s.stroke(strokes, (axis[0]*d, *axis[1:]), rings=rings,
                     sides=16 if width>.12 else 12, style="crest")

        # A high parting swept back from the brow to the withers.
        lock((.26, -.51, 1), .157, [
            (.012, -1.181, 2.291, 0), (.043, -1.312, 2.377, .61),
            (.137, -1.319, 2.513, .87), (.188, -1.169, 2.546, .95),
            (.194, -.937, 2.584, .93), (.266, -.711, 2.561, .69),
            (.396, -.577, 2.538, .37), (.487, -.426, 2.412, 0)], 14, .035)
        lock((.25, -.76, 1), .133, [
            (.13, -1.171, 2.271, 0), (.188, -1.332, 2.34, .65),
            (.298, -1.303, 2.439, .94), (.369, -1.141, 2.521, 1),
            (.429, -.955, 2.553, .73), (.568, -.764, 2.468, .33),
            (.61, -.646, 2.321, 0)], tip=.029)
        lock((.59, -.39, 1), .119, [
            (.054, -1.285, 2.242, 0), (.112, -1.405, 2.339, .48),
            (.193, -1.383, 2.411, .686), (.236, -1.291, 2.495, .62),
            (.266, -1.153, 2.523, .37), (.347, -1.07, 2.578, 0)], 10)
        # The malar tufts kick out and turn over the denser side locks.
        lock((.44, -1, .19), .137, [
            (.352, -1.193, 2.218, 0), (.459, -1.316, 2.194, .56),
            (.59, -1.337, 2.127, .84), (.712, -1.292, 2., 1),
            (.743, -1.322, 1.841, .74), (.697, -1.369, 1.696, .56),
            (.706, -1.346, 1.596, .32), (.772, -1.265, 1.472, 0)], 14, .031)
        lock((.61, -1, .13), .157, [
            (.359, -1.27, 2.048, 0), (.475, -1.367, 1.984, .63),
            (.57, -1.431, 1.848, 1), (.562, -1.447, 1.678, .86),
            (.545, -1.415, 1.518, .76), (.641, -1.357, 1.374, .58),
            (.733, -1.278, 1.287, .29), (.793, -1.21, 1.161, 0)], 14, .061)
        lock((.53, -1, .062), .111, [
            (.31, -1.266, 1.898, 0), (.439, -1.401, 1.83, .78),
            (.471, -1.439, 1.676, .91), (.444, -1.445, 1.504, .68),
            (.482, -1.456, 1.351, .37), (.582, -1.434, 1.262, 0)], 11)
        # Longer breast locks weave across the cut under the chin.
        lock((.26, -1, .119), .175, [
            (.218, -1.178, 1.637, 0), (.276, -1.37, 1.444, .87),
            (.378, -1.471, 1.276, .945), (.501, -1.404, 1.097, .896),
            (.538, -1.276, .941, .643), (.514, -1.236, .817, .42),
            (.487, -1.262, .712, .23), (.51, -1.259, .603, 0)], 15, .081)
        lock((.115, -1, .086), .154, [
            (.147, -1.273, 1.522, 0), (.125, -1.411, 1.311, .68),
            (.217, -1.492, 1.168, .956), (.246, -1.451, 1.063, 1),
            (.207, -1.394, .921, .761), (.244, -1.306, .786, .523),
            (.321, -1.246, .712, .32), (.375, -1.148, .588, 0)], 14, .041)
        lock((.31, -1, .078), .107, [
            (.138, -1.267, 1.404, 0), (.182, -1.496, 1.306, .72),
            (.279, -1.564, 1.207, .89), (.387, -1.517, 1.088, .719),
            (.426, -1.423, .945, .467), (.387, -1.364, .841, .26),
            (.403, -1.297, .722, 0)], 12, .029)
        # Waves from the ear over the leading edge of the shoulder.
        lock((1, -.69, .21), .191, [
            (.501, -1.03, 2.263, 0), (.628, -1.098, 2.317, .618),
            (.792, -1.074, 2.214, .975), (.877, -1.018, 1.978, 1),
            (.857, -1.086, 1.748, .91), (.823, -1.109, 1.529, .728),
            (.904, -1.001, 1.333, .57), (.993, -.891, 1.221, .31),
            (.976, -.817, 1.054, 0)], 17, .023)
        lock((1, -.648, .126), .131, [
            (.626, -1.074, 2.111, 0), (.72, -1.241, 2.092, .72),
            (.81, -1.245, 1.878, .94), (.808, -1.286, 1.719, .842),
            (.787, -1.265, 1.584, .599), (.862, -1.203, 1.406, .3),
            (.867, -1.147, 1.251, 0)], 14)
        lock((1, -.81, .054), .165, [
            (.564, -1.121, 1.655, 0), (.69, -1.217, 1.499, .561),
            (.733, -1.226, 1.347, .827), (.836, -1.101, 1.178, .935),
            (.929, -.941, 1.071, .85), (.943, -.847, .896, .611),
            (.914, -.887, .766, .396), (.854, -1.016, .701, .215),
            (.825, -1.124, .633, 0)], 15, .067)
        # The temple crest sweeps back across the withers, then rolls
        # towards the side. A second layer forms a cascade below it.
        for j in range(4):
            a = j/3
            q = sin(4.3*j+.95*d)
            x = .846-.297*a*a
            y = -.841+.927*a
            z = 2.34-.611*a*a
            lock((1, -.27+.688*a, .52), .179+.024*q, [
                (x-.46, y-.196, z-.013, 0), (x-.296, y-.151, z+.128, .607),
                (x-.167, y-.069, z+.143, .869), (x+.035, y+.164, z+.067, 1),
                (x+.142, y+.211, z-.103, .83), (x+.152, y+.188, z-.265, .748),
                (x+.137, y+.211, z-.422, .584), (x+.121, y+.304, z-.537, .36),
                (x+.097, y+.361, z-.658, 0)], 15, .058*q)
            lock((1, -.27+.782*a, .025), .166+.022*q, [
                (x-.238, y-.143, z-.178, 0), (x-.087, y-.087, z-.282, .661),
                (x+.073, y-.029, z-.437, 1), (x+.112, y+.056, z-.601, .884),
                (x+.154, y+.153, z-.743, .783), (x+.182, y+.158, z-.905, .552),
                (x+.115, y+.129, z-1.037+.091*q, .299),
                (x+.078, y+.076, z-1.172+.103*q, 0)], 15, .043)
        for j in range(2):
            a = .199*j
            lock((.33+.4*j, 1, .307), .182, [
                (.074+a, -.662, 2.443, 0), (.102+a, -.453, 2.491-.102*j, .74),
                (.161+a, -.214, 2.39-.083*j, 1), (.111+a, .014, 2.302-.065*j, .931),
                (.158+a, .245, 2.134-.084*j, .816), (.216+a, .372, 1.905-.108*j, .766),
                (.234+a, .482, 1.716-.183*j, .617), (.18+a, .51, 1.513-.149*j, .388),
                (.112+a, .537, 1.348-.149*j, 0)], 17, .068)
    # An oblique returning curl breaks the bilateral parting above the ears.
    s.stroke([(.085, -1.159, 2.326, 0, 0), (.078, -1.352, 2.394, .081, .062),
              (-.019, -1.386, 2.499, .128, .087), (-.068, -1.222, 2.603, .152, .116),
              (-.041, -.972, 2.658, .162, .112), (.079, -.708, 2.65, .147, .107),
              (.112, -.426, 2.573, .132, .096), (.021, -.148, 2.431, .097, .071),
              (-.047, -.038, 2.256, 0, 0)], (0., -.52, 1.), style="crest", rings=17, sides=16)
    s.stroke([(-.099, -1.235, 1.424, 0, 0), (.008, -1.391, 1.273, .114, .086),
              (.07, -1.497, 1.111, .139, .114), (-.023, -1.495, .947, .116, .103),
              (-.062, -1.417, .776, .095, .079), (.026, -1.282, .611, .047, .049),
              (.053, -1.114, .541, 0, 0)], -Y, style="crest", rings=14, sides=16)


def tail(s):
    s.stroke([(0, 1.65, .902, 0, 0), (-.161, 1.862, .738, .091, .09),
              (-.428, 1.98, .371, .084, .085), (-.71, 1.888, .111, .083, .084),
              (-1.031, 1.711, .089, .077, .079), (-1.116, 1.251, .087, .078, .077),
              (-1.127, .865, .082, .072, .074), (-1.137, .756, .08, 0, 0)],
             Z, rings=17, sides=10, rest=True)
    for i in range(4):
        off = .047*(i-1.5)-.014
        s.stroke([(-1.114, 1.101, .077, 0, 0), (-1.156+off*.72, .867, .113, .051, .069),
                  (-1.164+off, .675, .142, .063, .081), (-1.149+off, .422, .094, .041, .056),
                  (-1.073+off, .251, .066, 0, 0)], Z, style="lock", rest=True)


def geometry(detail="mid"):
    return Statue(detail, "carrara").carve(torso, paws, head, tufts, mantle, mane, tail)


def build(p):
    return geometry(p.detail).finish_casting("lion")
