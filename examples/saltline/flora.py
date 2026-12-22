"""Living things for Saltline: barked limbs, needle crowns, trailing flowers and agave.

Foliage is built from painted cards (see textures.py) around real stems, with
modelled needles and petals where a walker passes close enough to see them.
"""
from math import cos, pi, sin

import numpy as np

from kit import bezier, lin, mixed, unit

BARK_DARK, BARK, BARK_LIGHT = "#5C3B31", "#7E503C", "#C08250"
TERRACOTTA, TERRACOTTA_RIM, SOIL = "#8A5744", "#BA785A", "#3B2B20"
BRACKET = "#33525A"
GOLDEN = 2.399963


def limb(b, path, r0, r1, rng, sides=11, step=.14, cork=False, plate=.1):
    """A bough through `path`, tapering from r0 to r1.

    `cork` covers it in separate staggered plates of bark, raised over a dark
    core, as old pines grow them; otherwise it is one furrowed tube.
    """
    path = np.asarray(path, float)
    length = np.linalg.norm(np.diff(path, axis=0), axis=1).sum()
    n = max(4, int(length/step)+1)
    t = np.linspace(0, 1, n)
    centre = bezier(path, t)
    tangent = unit(np.gradient(centre, axis=0))
    side = np.zeros_like(centre)
    side[0] = unit(np.cross(tangent[0], (0, 1., 0)))
    for i in range(1, n):
        side[i] = unit(side[i-1]-tangent[i]*np.dot(side[i-1], tangent[i]))
    other = np.cross(tangent, side)
    girth = r0+(r1-r0)*t**.8

    def skin(s, a, swell):
        """A point at share `s` of the length, angle `a` around, `swell` times the girth out."""
        def lerp(v):
            return np.array([np.interp(s, t, v[:, k]) for k in range(3)])
        out = unit(lerp(side))*cos(a)+unit(lerp(other))*sin(a)
        return lerp(centre)+out*np.interp(s, t, girth)*swell

    around = sides if not cork else max(6, sides//2+2)
    # Columns run clockwise about the direction of growth, which faces the skin outward.
    angle = -np.arange(around)*2*pi/around
    ridge = rng.uniform(.86, 1.12, around)
    core = np.stack([[skin(s, a, r*(.88 if cork else 1.)) for a, r in zip(angle, ridge)] for s in t])
    if cork:
        colour = np.broadcast_to(lin(BARK_DARK), core.shape).copy()
    else:
        tone = np.clip((ridge-.86)*3.4+rng.uniform(-.2, .2, (n, around)), 0, 1)[..., None]
        colour = lin(BARK_DARK)*(1-tone)+lin(BARK_LIGHT)*tone
    b.grid(colour, core, "bark", smooth=False, cyclic=True)
    for end, ahead in ((0, False), (n-1, True)):
        ring, hub = core[end], core[end].mean(0)
        for j in range(around):
            u, v = ring[j], ring[(j+1) % around]
            b.polys(BARK, [(hub, v, u) if ahead else (hub, u, v)], "bark")
    if not cork:
        return centre
    tones = ("#80503A", "#88583F", "#794A36", "#936646", "#734634", "#84533C")
    columns = max(7, int(2*pi*r0/plate))
    wide = 2*pi/columns
    for c in range(columns):
        s = -rng.uniform(0, .25)/length
        while s < 1:
            # Plates shorten as the bough thins.
            tall = rng.uniform(1.8, 4.2)*plate*(1-.45*max(s, 0.))/length
            lo, hi = s, s+tall*rng.uniform(.9, 1.15)
            s += tall
            lo, hi = max(lo, 0.), min(hi, 1.)
            if hi-lo < .04/length:
                continue
            a0 = (c+rng.uniform(-.3, .3))*wide+2.2*lo*(r0-r1)
            span = wide*rng.uniform(.85, 1.3)
            lift = rng.uniform(1.0, 1.05)
            lean = rng.uniform(-.45, .45)*wide
            # A pointed, ragged flake: narrow at both ends, humped along the middle.
            rows = []
            for share, pinch in ((0., rng.uniform(.35, .75)), (rng.uniform(.35, .65), 1.), (1., rng.uniform(.3, .7))):
                middle = a0+lean*(share-.5)+rng.uniform(-.1, .1)*wide
                row = []
                for k, v in enumerate((-.5, -.22, .24, .5)):
                    u = lo+(hi-lo)*np.clip(share+rng.uniform(-.04, .04), 0., 1.)
                    edge = k in (0, 3)
                    row.append(skin(u, middle-span*pinch*v, .9 if edge else lift*rng.uniform(.97, 1.03)))
                rows.append(row)
            patch = np.array(rows)
            base = lin(tones[int(rng.integers(len(tones)))])
            shade = np.broadcast_to(base, patch.shape).copy()
            shade[:, 0] *= .66
            shade[:, 3] *= .76
            shade[0] *= .9
            b.grid(shade, patch, "bark", smooth=False)
    return centre


def needle_pad(b, centre, spread, rng, count=28, depth=.7, height=.3, card=(.62, .98)):
    """A flat cloud of needle sprays on painted cards, fuller at its middle."""
    tints = ("#FFFFC6", "#B9C07C", "#F2EC90", "#AEBB6C", "#FFF9B0", "#D5E08A")
    for i in range(count):
        a = i*GOLDEN+rng.uniform(-.4, .4)
        r = ((i+.5)/count)**.55
        at = np.asarray(centre, float)+(cos(a)*spread*r, sin(a)*spread*depth*r,
                                        height*spread*(1-r*r)+rng.uniform(-.02, .09))
        size = spread*rng.uniform(*card)
        tint = tints[int(rng.integers(len(tints)))]
        # Mostly tilted up to the light, some standing to give the pad a side.
        pitch = rng.uniform(-78, -28) if i % 3 else rng.uniform(-18, 22)
        b.card(tint, at, size, size, "needles", turn=rng.uniform(0, 360), pitch=pitch, spin=rng.uniform(-42, 42))
        if i % 2 == 0:
            b.card("#A4AE70", at-(0, 0, .03), size*.96, size*.96, "needles", turn=np.degrees(a), pitch=-66)


SUNLIT = ("#C9CF3C", "#E6D94E", "#A9BC34", "#F0E466", "#94AC32")
SHADED = ("#4F6D28", "#6B862A", "#3F5C2C", "#7C942C")


def tuft(b, at, outward, length, rng, needles=18, width=.0028, tones=None):
    """A burst of single needles from one bud, leaning toward `outward`.

    The needles lie on two cones about the bud's axis, a little out from the
    bud, so none passes through another.
    """
    at = np.asarray(at, float)
    axis = unit(outward)
    if tones is None:
        tones = SUNLIT if axis[2] > .15 else SHADED
    side = unit(np.cross(axis, (0, 0, 1.) if abs(axis[2]) < .9 else (1., 0, 0)))
    up = np.cross(side, axis)
    inner = max(3, round(needles*.4))
    start = rng.uniform(0, 2*pi)
    tris = []
    for count, spread in ((inner, rng.uniform(.4, .55)), (needles-inner, rng.uniform(1., 1.3))):
        turn = start+2*pi*(np.arange(count)+rng.uniform(-.08, .08, count))/count
        ring = np.cos(turn)[:, None]*side+np.sin(turn)[:, None]*up
        heading = np.cos(spread)*axis+np.sin(spread)*ring
        across = np.cross(axis, ring)*width
        base = at+heading*length*.24
        far = at+heading*length*rng.uniform(.72, 1.12, (count, 1))
        tris.append(np.stack([base-across, base+across, far], axis=1))
        start += pi/max(count, 1)
    tri = np.concatenate(tris)
    face = np.cross(tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0])
    back = face @ (axis+(0, 0, .35)) < 0
    tri[back] = tri[back][:, [1, 0, 2]]
    face[back] *= -1
    tone = lin(tones[int(rng.integers(len(tones)))])
    colour = np.stack([tone*.62, tone*.62, tone*1.12])
    b.add("leaf", tri.reshape(-1, 3), np.repeat(unit(face), 3, axis=0), np.tile(colour, (needles, 1)),
          np.arange(needles*3).reshape(-1, 3))


def crown(b, centre, spread, rng, depth=.7, height=.4, density=170, length=.12, needles=18):
    """Needle tufts over the skin of a flat crown cloud, mostly on top and round the rim."""
    centre = np.asarray(centre, float)
    for _ in range(int(density*spread*spread)+8):
        d = unit(rng.normal(0, 1, 3))
        if d[2] < -.3 and rng.random() < .65:
            d[2] *= -1
        at = centre+d*(spread*1.03, spread*depth*1.03, spread*height)+(0, 0, spread*.14)
        tuft(b, at, d+(0, 0, .45), length*rng.uniform(.8, 1.2), rng, needles)


def sprig(b, centre, width, reach, rng, shoots=4):
    """Modelled needles on short shoots, for the lower edge of a near crown."""
    tones = ("#AFC53D", "#EFD74A", "#729737", "#8B9E36", "#F0E266")
    for _ in range(shoots):
        root = np.asarray(centre, float)+rng.uniform((-.5, -.2, 0), (.5, .2, .5))*(width, width, .16)
        axis = unit((rng.uniform(-.5, .9), rng.uniform(-.6, .2), rng.uniform(.15, .9)))
        tip = root+axis*reach*.55
        b.sweep("#56383A", [root-axis*.03, tip], .0034, "bark", 3, caps=False)
        side = unit(np.cross(axis, (0, 0, 1.)))
        up = np.cross(side, axis)
        for k in range(20):
            # Needles leave the shoot in a spiral, leaning along it.
            a = k*GOLDEN
            base = root+(tip-root)*(.2+.8*k/20)
            out = unit(axis*.75+(side*cos(a)+up*sin(a))*.8)
            far = base+out*reach*rng.uniform(.45, .85)
            across = unit(np.cross(out, (0, -1., .2)))*.0034
            b.polys(tones[int(rng.integers(len(tones)))], [(base-across, base+across, far)], "leaf")


LEAVES = ("#5F8E24", "#42711F", "#7DA32C", "#2F5C27", "#92B434")
PINKS = ("#EC1C6C", "#D4085A", "#FF2F7C", "#F74E94", "#C40E66")


def leaf(b, at, length, rng, aim=(0, -.3, -.4)):
    """One pointed leaf, turned roughly toward the street."""
    along = unit(np.asarray(aim)+rng.normal(0, .65, 3))
    face = unit((rng.uniform(-.5, .5), -1., rng.uniform(.1, 1.3)))
    side = unit(np.cross(face, along))
    a = np.asarray(at, float)
    shape = ((0, 0), (.32, .31), (.7, .24), (1, 0), (.7, -.24), (.32, -.31))
    b.polys(LEAVES[int(rng.integers(len(LEAVES)))],
            [[a+along*length*u+side*length*v for u, v in shape][::-1]], "leaf")


def blossom(b, at, radius, rng):
    """A bougainvillea bloom: three cupped bracts round a pale eye."""
    normal = unit((rng.uniform(-.6, .6), -1., rng.uniform(-.1, 1.)))
    across = unit(np.cross(normal, (0, 0, 1.)))
    upward = np.cross(across, normal)
    c = np.asarray(at, float)
    first = rng.uniform(0, 2*pi)
    colour = PINKS[int(rng.integers(len(PINKS)))]
    for k in range(3):
        a = first+k*2*pi/3
        out = across*cos(a)+upward*sin(a)
        side = np.cross(normal, out)
        # An almond-shaped bract: a full shoulder on one side of the point, a long sweep on the other.
        shape = [c+(out*u+side*v+normal*lift)*radius
                 for u, v, lift in ((0, 0, 0), (.42, .5, .17), (.9, .36, .25), (1.28, 0, .3), (.55, -.48, .17))]
        if np.dot(np.cross(shape[1]-shape[0], shape[-1]-shape[0]), normal) < 0:
            shape = shape[::-1]
        b.polys(colour, [shape], "petal")
    eye = [c+normal*radius*.24+(across*cos(a)+upward*sin(a))*radius*.27 for a in (0, 2.1, 4.2)]
    if np.dot(np.cross(eye[1]-eye[0], eye[2]-eye[0]), normal) < 0:
        eye = eye[::-1]
    b.polys("#FFF0B4", [eye], "petal")


def trough(b, size, length=.8, depth=.32, height=.22):
    """A terracotta window box centred on the origin, its front toward -Y. Dimensions scale with `size`."""
    w, d, h = length*size, depth*size, height*size
    b.box(TERRACOTTA, (0, 0, 0), (w, d, h), "stone")
    b.box(TERRACOTTA_RIM, (0, 0, h*.45), (w+.045*size, d+.03*size, h*.23), "stone")
    b.box(SOIL, (0, 0, h*.58), (w-.03*size, d-.03*size, .012*size), "bark")
    for x in (-w*.31, w*.31):
        b.box(BRACKET, (x, 0, -h*.54), (.04*size, d+.06*size, .038*size), "iron")
        b.box(BRACKET, (x, d*.59, 0), (.04*size, .036*size, h*1.28), "iron")


def cascade(b, size, rng, flowering, lush, anchor=(0, 0, 0)):
    """Growth spilling over the front lip of a box: a loose mound and trailing shoots.

    `lush` 0 is painted cards only, for the distance; 1 and 2 are modelled leaves
    and blooms with gaps between them.
    """
    o = np.asarray(anchor, float)
    if lush == 0:
        for i in range(8):
            at = o+(rng.uniform(-.3, .3)*size, -size*rng.uniform(.06, .2), size*rng.uniform(-.45, .2))
            s = size*rng.uniform(.4, .6)
            b.card("#FFF1EA", at, s, s, "bloom" if flowering and i % 3 else "vines", turn=rng.uniform(-50, 50),
                   pitch=rng.uniform(-14, 30), spin=rng.uniform(-90, 90))
        return
    # Sprays at the back give the mass its body; the modelled growth stands before them.
    for i in range(3+3*lush):
        at = o+(rng.uniform(-.28, .28)*size, -size*rng.uniform(.02, .11), size*rng.uniform(-.42, .13))
        s = size*rng.uniform(.34, .47)
        pink = flowering and i % 2
        b.card("#FFE2EC" if pink else "#7F9358", at, s, s, "bloom" if pink else "vines", turn=rng.uniform(-35, 35),
               pitch=rng.uniform(-10, 14), spin=rng.uniform(-180, 180))
    clumps = (0, 27, 68)[lush]
    for i in range(clumps):
        u, v = rng.uniform(-1, 1), (i+rng.random())/clumps
        swell = np.sqrt(max(0., 1-u*u))*(.4+.6*sin(pi*min(1., v*.85+.12)))
        at = o+(u*size*.46*(1-.3*v)+rng.uniform(-.07, .07)*size, -size*(.07+.22*swell*rng.uniform(.5, 1.15)),
                size*(.23-.74*v+rng.uniform(-.09, .09)))
        if rng.random() < .14:
            continue  # a hole in the mass, so the wall and the sprays behind show through
        in_flower = flowering and i % 5 not in (0,) and v < .9 and (u > -.55 or v > .5)
        if in_flower:
            for _ in range(int(rng.integers(5, 10))):
                blossom(b, at+rng.normal(0, .042, 3)*size, size*rng.uniform(.04, .06), rng)
        for _ in range(4 if in_flower else 9):
            leaf(b, at+rng.normal(0, .045, 3)*size+(0, .02*size, 0), size*rng.uniform(.075, .115), rng)
    # Loose sprays reach up and out of the mass, so its edge is ragged from every side.
    for j in range((0, 4, 9)[lush]):
        side = 1 if j % 2 else -1
        start = o+(side*size*rng.uniform(.1, .32), -size*rng.uniform(.1, .2), size*rng.uniform(-.25, .14))
        reach = np.array((side*rng.uniform(.14, .36), -rng.uniform(.02, .16), rng.uniform(-.12, .26)))*size
        path = bezier([start, start+reach*.55+(0, 0, .12*size), start+reach], np.linspace(0, 1, 5))
        b.sweep("#5E6A30", path, .004*size, "satin", 3, caps=False)
        for k in range(2, 9):
            p = bezier(path, np.array([k/8.5]))[0]
            leaf(b, p+rng.normal(0, .01, 3)*size, size*rng.uniform(.06, .09)*(1-.04*k), rng, aim=((-1)**k*.6, -.4, .2))
        if flowering and j % 3 != 2:
            for _ in range(int(rng.integers(3, 6))):
                blossom(b, path[-1]+rng.normal(0, .032, 3)*size, size*rng.uniform(.032, .048), rng)
    shoots = (0, 6, 10)[lush]
    for j in range(shoots):
        x = ((j+rng.random())/shoots-.5)*size*1.0
        start = o+(x*.8, -size*rng.uniform(.12, .22), size*rng.uniform(-.14, .08))
        drop = size*rng.uniform(.26, .95)*(1.15 if abs(x) > size*.3 else 1.)
        mid = start+(x*.28, -size*rng.uniform(.05, .14), -drop*.42)
        end = start+(x*.4+rng.uniform(-.14, .14)*size, -size*rng.uniform(.0, .1), -drop)
        path = bezier([start, mid, end], np.linspace(0, 1, 6))
        b.sweep("#5E6A30", path, .0045*size, "satin", 3, caps=False)
        for k in range(1, 12):
            p = bezier(path, np.array([k/11.5]))[0]
            leaf(b, p+rng.normal(0, .012, 3)*size, size*rng.uniform(.075, .11)*(1-.03*k), rng, aim=((-1)**k*.8, -.2, -.5))
        if flowering and j % 2:
            for _ in range(3):
                blossom(b, path[-1]+rng.normal(0, .025, 3)*size, size*rng.uniform(.03, .042), rng)


def agave(b, centre, size, rng, blades=30):
    """A rosette of channelled blades with pale edges. `size` is about the blade length."""
    tones = ("#598073", "#4C7860", "#899E5B", "#426C5C")
    centre = np.asarray(centre, float)
    t = np.linspace(0, 1, 6)[:, None]
    for j in range(blades):
        a = j*GOLDEN+rng.uniform(-.15, .15)
        age = j/blades  # 0 is the upright heart, 1 the splayed outer ring
        length = size*(.55+.55*age**.5)*rng.uniform(.88, 1.1)
        lift = 1.38-1.05*age+rng.uniform(-.1, .1)
        out = np.array((cos(a), sin(a), 0))
        across = np.array((-sin(a), cos(a), 0))
        up = np.array((0, 0, 1.))
        root = centre+out*size*.04
        mid = root+(out*cos(lift)+up*sin(lift))*length*.6
        tip = mid+(out*cos(lift-.55)+up*sin(lift-.55))*length*.46
        spine = (1-t)**2*root+2*t*(1-t)*mid+t*t*tip
        wide = size*.095*np.sin(np.pi*(.12+.88*t))**.8*(1-t**5)+.0012
        dish = up*(wide*.45)
        rows = np.stack([spine+across*wide+dish, spine+across*wide*.82+dish*.7, spine,
                         spine-across*wide*.82+dish*.7, spine-across*wide+dish], axis=1)
        body = lin(tones[int(rng.integers(len(tones)))])
        rim = lin("#D6C976")
        colour = np.stack([rim, body, mixed("#37584A", body, .3), body, rim])
        b.grid(np.broadcast_to(colour, (len(t), 5, 3)).copy(), rows, "leaf", smooth=False)


def blossoms_upright(b, centre, rng, stems=19, colour="#FFD643", spread=.19):
    """A pot's worth of small five-petalled flowers on stalks."""
    for i in range(stems):
        a = i*GOLDEN
        r = spread*((i+.5)/stems)**.5
        h = .3+.3*rng.random()
        head = np.array((centre[0]+r*cos(a), centre[1]+r*sin(a)*.85, centre[2]+h))
        b.sweep("#3D682E", [(centre[0]+r*.3*cos(a), centre[1]+r*.3*sin(a), centre[2]), head], .004, "satin", 3,
                caps=False)
        for k in range(5):
            w = k*1.2566
            b.orb(colour, head+(.019*cos(w), -.004, .019*sin(w)), (.017, .009, .017), "lit", 5, 2)
        b.orb("#E89A20", head-(0, .012, 0), .008, "matte", 5, 2)
