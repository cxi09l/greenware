"""The opposite ends share a true radial opening and an inclined portal spring."""
from math import atan2, pi, cos, sin
import numpy as np

from atelier import Atelier, TAU, X, Y, Z
from bays import arch, order_arch, crest
from tides import SPRING


def rose(w, radius, segments):
    """Pierced wheel with one petal and one interstitial light per sector."""
    # The north rose backs the silhouette of the clock. The tracery here
    # is pale stone with gilt stops so the darker moving rings stay distinct.
    tracery = "ivory" if segments == 16 else "bronze"
    center = (0, 0, 0)
    for face in (-1, 1):
        ring = w.local(yaw=180 if face > 0 else 0)
        for role, r1, r2, y, d in (
            ("limestone", -.008, .709, -.545, .146),
            ("carrara", .096, .42, -.649, .132),
            ("gilt", .003, .128, -.716, .096),
            ("bronze", .555, .685, -.628, .093),
        ):
            ring.band(role, (0, y, 0), radius+r1, radius+r2, d, a0=0, a1=TAU, div=segments*4)
        for i in range(segments):
            angle = TAU*i/segments
            outward = np.array([sin(angle), 0, cos(angle)])
            across = np.array([cos(angle), 0, -sin(angle)])
            window = ring.local((radius+.45)*outward - .722*Y, axes=(across, Y, outward))
            window.gem("gilt", (0, 0, 0), .18, .258, .09, 4)
    for r, width, role in ((.175, .14, "gilt"), (.401, .088, tracery),
                           (.925, .08, tracery), (.98, .108, "bronze")):
        w.band(role, center, r*radius-width*.5, r*radius+width*.5, .29,
               a0=0, a1=TAU, div=segments*4)
    # The network has exact reflected tips, including the piercing at each cusp.
    for i in range(segments):
        angle = TAU*i/segments
        outward = np.array([sin(angle), 0, cos(angle)])
        across = np.array([cos(angle), 0, -sin(angle)])
        cell = w.local(axes=(across, Y, outward))
        cell.box(tracery, (0, 0, .289*radius), (.076, .198, .248*radius))
        # Land the two sides on the intervening mullion. The first iteration
        # let neighbouring petals pass through each other inside the bar.
        tall = .678*radius
        length = radius*.519
        width = radius*(.568 if segments==16 else .548)*sin(pi/segments)
        a = np.arange(15)*TAU/14
        path = np.column_stack((width*np.sin(a), 0*a, tall+.5*length*np.cos(a)))
        cell.pipe(tracery, path, .047 if segments==16 else .061, 6, up=Y)
        cell.gem("gilt", (0, -.102, .408*radius), .126, .143, .09, 8)
        angle += pi/segments
        d = np.array([sin(angle), 0, cos(angle)])
        w.beam(tracery, .401*radius*d, .991*radius*d, .095, .141)
    for sign in (1, -1):
        face = w.local(yaw=0 if sign < 0 else 180)
        face.corona((0, -.03, 0), radius*.215, rays=segments)
        face.gem("gilt", (0, -.051, 0), radius*.093, radius*.093, radius*.11, segments)


def radial_wall(s, radius, bottom, rise):
    # The jamb runs straight from the impost down to the door head. Include
    # both lower corners in the ray list so the mating horizontal edge is exact.
    maximum = 9.5
    limit = SPRING - bottom
    corner = pi-atan2(maximum, limit)
    a = np.unique(np.r_[np.linspace(0, TAU, 65), corner, TAU-corner])
    right, up = np.sin(a), np.cos(a)
    axes = np.column_stack((right, 0*a, up))
    ext = np.where(up>=0, maximum, np.minimum(maximum/np.maximum(np.abs(right), 1e-6),
                                              limit/np.maximum(-up, 1.e-6)))
    top = axes*ext[:, None]
    start, end = -Y*.48, Y*.48
    lo, hi = axes*radius+rise*Z, top
    # The ring is radially parameterised so the face UVs follow the actual stone.
    uv = np.stack((lo, hi))[:, :, (0, 2)] / (3., -3.)
    s.grid("limestone", [lo+start, hi+start], -Y, uv=uv)
    s.grid("limestone", [lo+end, hi+end], -Y, uv=uv, reverse=True)
    s.grid("limestone", [lo+start, lo+end], [axes, axes], reverse=True)
    s.strip("limestone", hi+start, hi+end, closed=False)
    # Separate copper-to-stone cornice above each end wall.
    s.band("carrara", (0, -.598, 0), 8.886, 9.664, .396, div=44)
    s.band("bronze", (0, -.817, 0), 9.46, 9.788, .171, div=44)
    s.band("gilt", (0, -.813, 0), 8.986, 9.184, .073, div=44)
    s.band("patina", (0, -.298, 0), 9.435, 9.81, .848, div=44)


def tympanum(s, south):
    """Blue glass and water-gilt voussoirs return down the sides of the rose."""
    inner, outer = (6.60 if south else 5.516), 8.537
    sectors = 10 if south else 8
    a = np.linspace(-pi/2, pi/2, 121)
    pole = np.column_stack((np.sin(a), 0*a, np.cos(a)))
    for back in (False, True):
        face = s.local((0, .48 if back else -.48, 0), yaw=180 if back else 0)
        face.band("lapis", (0, -.067, 0), inner, outer, .147, div=60)
        uv = np.stack(np.meshgrid(np.linspace(0, sectors, len(a)), [1., 0.]), axis=-1)
        face.grid("tideglass", [r*pole-.151*Y for r in (inner, outer)], -Y, uv=uv)
        for r, role, half, depth in (
            (inner-.242, "carrara", .155, .124),
            (inner, "gilt", .087, .159), (outer, "gilt", .093, .176),
            (outer+.196, "carrara", .103, .121),
        ):
            face.band(role, (0, -depth, 0), r-half, r+half, 2*depth, div=60)
        for i in range(1, sectors):
            phi = pi*(i/sectors-.5)
            radial = np.array((sin(phi), 0, cos(phi)))
            across = np.array((cos(phi), 0, -sin(phi)))
            cartouche = face.local(axes=(across, Y, radial))
            hinge = (inner+outer)/2
            cartouche.box("bronze", (0, -.194, hinge), (.144, .124, outer-inner))
            cartouche.gem("gilt", (0, -.234, hinge), .251, .419, .101, 6)
            cartouche.gem("verde", (0, -.314, hinge), .096, .196, .067, 8)
        for sign in (-1, 1):
            pier = face.local((sign*(inner+outer)/2, 0, -2.578))
            width = outer-inner
            pier.box("verde", (0, -.077, -.011), (width+.18, .184, 4.430))
            pier.box("lapis", (0, -.171, 0), (width-.221, .095, 4.679))
            pier.box("carrara", (0, -.164, 2.391), (width+.717, .367, .374))
            pier.box("carrara", (0, -.167, -2.402), (width+.512, .349, .352))
            for hand in (-1, 1):
                pier.box("gilt", (hand*(width/2-.102), -.208, -.012), (.113, .179, 4.528))
            pier.fan((0, -.221, .481), width*.794, 1.33, n=9)
            pier.gem("gilt", (0, -.223, -.666), .417, 1.239, .148, 6)
            pier.gem("verde", (0, -.316, -.666), .211, .67, .098, 6)


def opening(s, south):
    sill, spring, radius = (0, 4.89, 3.18) if south else (1.4, 5.43, 2.766)
    arch(s, "limestone", 9.5, 0, .96, sill, spring, radius, 8.826, n=32)
    if not south:
        # A solid relief transom above the north opening gives a darker
        # ground to the descending meridians without narrowing the passage.
        a = np.linspace(0, pi, 33)
        ring = np.column_stack((radius*np.cos(a), 0*a, spring+radius*np.sin(a)))
        front, back = ring-.149*Y, ring+.149*Y
        s.flat("verde", [front, back[::-1]])
        s.strip("verde", back, front)
        s.box("bronze", (0,0,spring+.048), (5.551,.473,.142), bevel=.023)
        s.box("verde", (0,0,4.836), (5.563,.332,1.172))
        s.box("bronze", (0,0,4.233), (5.591,.521,.166), bevel=.035)
        for yaw in (0,180):
            lintel = s.local((0,0,spring), yaw=yaw)
            lintel.band("gilt", (0,-.168,0), 2.573, 2.657, .078, div=32)
            lintel.fan((0,-.157,.174), 3.99, 2.197, n=17)
            band = s.local((0,-.187 if yaw==0 else .187,4.854), yaw=yaw)
            band.flat("tideglass", [(-2.713,0,-.504),(2.713,0,-.504),
                                    (2.713,0,.504),(-2.713,0,.504)],
                      tone=.65, uv=[(0,1),(4,1),(4,0),(0,0)])
            for z in (-.527,.527):
                band.box("gilt", (0,0,z), (5.514,.108,.071))
    for sign in (-1, 1):
        face = s.local((0, .48*sign, 0), yaw=0 if sign < 0 else 180)
        order_arch(face, radius-.015, spring, -.166, spring-sill,
                   .641, .332, "carrara", n=32)
        order_arch(face, radius+.124, spring, -.365, spring-sill, .108, .123,
                   "gilt", n=32)
        order_arch(face, radius+.523, spring, -.32, spring-sill, .164, .178,
                   "bronze", n=32)
        face.box("limestone", (0, -.286, spring+radius+.367), (.836, .514, .772), bevel=.051)
        face.fan((0, -.543, spring+radius+.074), .759, .585, n=8)
        for side in (-1, 1):
            face.box("carrara", ((radius+.35)*side, -.251, spring), (.974, .574, .269))
            face.box("limestone", ((radius+.35)*side, -.222, sill+.451), (.993, .597, .902))
            face.box("verde", (side*6.494, -.069, (sill+8.53)/2), (4.441, .181, 8.53-sill))
            face.box("limestone", (side*6.494, -.192, (sill+8.53)/2), (4.18, .109, 8.23-sill))
            crest(face, (side*6.494, -.267, (sill+8.53)/2), 1.354)
            for hand in (-1, 1):
                face.box("carrara", (side*6.494+hand*2.11, -.193, (sill+8.53)/2),
                         (.227, .302, 8.44-sill))
    # Painted bronze doors rest open against the reveals on either side.
    for side in (-1, 1):
        hinge = s.local((side*(radius-.188), .738, sill), yaw=side*87)
        height = (spring if south else 4.15)-sill-.154
        width = radius-.093
        x = .5*width*side
        hinge.box("bronze_dark", (x, 0, height/2+.072), (width, .172, height), bevel=.045)
        for direction in (-1, 1):
            leaf = hinge.local((x, direction*.09, .072), yaw=180 if direction>0 else 0)
            for i in range(3):
                z = height*(i+.5)/3
                leaf.box("bronze", (0, -.018, z), (width-.26, .087, height/3-.14), bevel=.028)
                leaf.box("verde", (0, -.077, z), (width-.47, .059, height/3-.29))
                leaf.corona((0, -.119, z), (height/3-.32)*.48, rays=10)


def end_wall(south):
    s = Atelier()
    opening(s, south)
    ring = s.local((0, 0, SPRING))
    radius, rise = (2.703, 2.632) if south else (4.534, 0.)
    radial_wall(ring, radius, 8.826, rise)
    rose(ring.local((0, 0, rise)), radius, 12 if south else 16)
    tympanum(ring, south)
    # The side galleries stop against their end walls below the pavilions.
    for side in (-1, 1):
        s.box("limestone", (side*12.221, 0, 6.50), (5.442, .904, 13.))
        s.box("verde", (side*11.928, .512, 6.46), (3.807, .15, 7.771))
        panel = s.local((side*11.928, .628, 6.46), yaw=180)
        crest(panel, size=1.71)
        for z in (2.618, 10.388):
            s.box("gilt", (side*11.928, .61, z), (3.962, .132, .132))
    s.join_plane(2, 0. if south else 1.4, 4.89 if south else 5.43, SPRING)
    for side in (-1, 1):
        s.box("limestone", (side*9.367, -.427, 13.82), (1.163, 1.439, .36), bevel=.046)
        s.box("bronze", (side*9.367, -.427, 13.574), (1.256, 1.573, .132), bevel=.035)
    s.join_plane(2, 0., direction=-1)
    s.contact(strength=.42)
    return s


def end_asset(south):
    name = "entrance" if south else "belvedere"
    extent = 3.17 if south else 2.75
    collisions = [(word, (side*(14.838+extent)/2, 0, 4.), (14.838-extent, 1.31, 8.))
                  for side, word in ((-1, "left"), (1, "right"))]
    return end_wall(south).finish(name, collisions)
