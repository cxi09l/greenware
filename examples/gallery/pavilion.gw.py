"""Corner pavilions with an open octagonal loggia and a ribbed copper cap."""
from math import pi, cos, sin

import numpy as np
from atelier import Atelier, X, Y, Z, TAU
from bays import arch, order_arch, fanlight


def tower(s):
    for z, top, width, role in ((0, .382, 7.765, "limestone"), (.382, .8, 7.374, "verde"),
                                 (.8, 1.15, 7.526, "limestone"), (1.15, 1.3, 7.299, "carrara")):
        s.box(role, (0, 0, (z+top)/2), (width, width, top-z), clip=.206, bevel=.045)
    # A lapis recess catches the shadow of each arched grille.
    s.box("lapis", (0, 0, 6.06), (5.574, 5.574, 9.52))
    for i in range(4):
        f = s.local(yaw=90*i).local((0, -3.126, 0))
        if i == 2:
            f.box("limestone", (0, 0, 6.06), (6.92, .663, 9.52))
        else:
            arch(f, "limestone", 2.766, 0, .748, 1.3, 6.73, 1.973, 10.82, n=16)
            order_arch(f, 1.953, 6.73, -.464, 5.43, .31, .254, "carrara", n=16)
            order_arch(f, 2.231, 6.73, -.575, 5.43, .118, .12, "gilt", n=16)
            fanlight(f, 1.962, 6.73, 1.3, -.173, bars=5)
            f.box("limestone", (0, -.54, 8.99), (.727, .353, .785), bevel=.043)
            f.fan((0, -.723, 8.729), .625, .516, n=7)
            f.box("verde", (0, -.421, 10.19), (5.814, .187, .493))
            f.box("gilt", (0, -.53, 10.52), (5.814, .123, .142))
            f.box("limestone", (0, -.376, 6.653), (4.964, .464, .253))
        # One chamfered pier at each corner completes both adjoining façades.
        pier = f.local((3.094, 0, 0))
        pier.box("limestone", (0, 0, 6.06), (1.194, 1.205, 9.52), clip=.158)
        for z, height, size, role in (
            (1.593, .586, 1.392, "carrara"), (1.937, .102, 1.324, "bronze"),
            (6.694, .211, 1.276, "carrara"), (9.815, .359, 1.303, "verde"),
            (10.061, .133, 1.398, "gilt"), (10.472, .685, 1.484, "carrara")
        ):
            pier.box(role, (0, 0, z), (size, size, height), clip=.165, bevel=.024)
    for bottom, top, size, role in ((10.82, 11.01, 7.472, "verde"), (11.01, 11.19, 7.73, "carrara"),
                                    (11.19, 11.37, 7.881, "limestone"), (11.37, 11.47, 7.94, "bronze"),
                                    (11.47, 11.78, 7.817, "limestone")):
        s.box(role, (0, 0, .5*(bottom+top)), (size, size, top-bottom), clip=.279, bevel=.038)


def belfry(s):
    # An open octagonal loggia. Every bay transmits light through the turret.
    s.lathe("carrara", [(3.734, 11.78), (3.661, 12.08), (3.496, 12.202)], 8, faceted=True, phase=pi/8)
    r = 3.046
    for i in range(8):
        p = s.local(yaw=45*i).local((0, -r*cos(pi/8), 0))
        pier = p.local((r*sin(pi/8), 0, 0))
        pier.lathe("carrara", [(.357, 12.202), (.309, 12.452), (.198, 12.583),
                               (.189, 14.99), (.287, 15.241)], sides=10, caps=False)
        pier.lathe("gilt", [(.248, 14.991), (.294, 15.028), (.299, 15.128)], sides=10)
        pier.box("limestone", (0, 0, 15.262), (.68, .68, .148))
        arch(p, "limestone", r*sin(pi/8), 0, .461, 15.336, 15.365, .895, 16.671, n=10)
        p.band("bronze", (0, -.254, 15.365), .89, .989, .11, div=10)
        p.box("verde", (0, 0, 12.515), (2.104, .482, .627))
        p.box("gilt", (0, 0, 12.852), (2.061, .566, .129))
        p.box("limestone", (0, 0, 16.422), (.371, .666, .429), bevel=.041)
    s.lathe("limestone", [(3.41, 16.671), (3.59, 16.88), (3.619, 17.053)], 8, faceted=True, phase=pi/8)


def tide_bell(s):
    """A tide bell suspended from the crown on its yoke and two bronze straps."""
    # The beam is borne by the continuous masonry above the eight arches.
    s.box("teak", (0, 0, 16.451), (5.967, .387, .439), bevel=.048)
    s.box("teak", (0, 0, 15.977), (2.966, .482, .369), bevel=.046)
    for hand in (-1, 1):
        p = s.local((hand*.873, 0, 0))
        p.box("bronze", (0, 0, 16.219), (.184, .548, .998), bevel=.036)
        for angle in (0, 180):
            p.local(yaw=angle).gem("gilt", (0, -.274, 15.955), .067, .067, .043)
    # A single turned hollow casting seen both from above and from the quay.
    profile = [(.194, 15.513), (.462, 15.38), (.523, 14.872), (.612, 14.511),
               (.746, 14.234), (.915, 14.027), (1.019, 14.047), (1.016, 14.141),
               (.901, 14.222), (.732, 14.496), (.621, 14.873), (.574, 15.422),
               (.479, 15.561), (.285, 15.645), (.229, 15.846)]
    s.lathe("bronze", profile, 24)
    s.lathe("gilt", [(1.018, 14.075), (1.041, 14.109), (1.026, 14.167),
                     (.945, 14.205)], 24, caps=False)
    s.lathe("gilt", [(.594, 15.287), (.631, 15.327), (.623, 15.378),
                     (.567, 15.433)], 24, caps=False)
    s.lathe("bronze", [(.086, 13.636), (.097, 13.731), (.203, 13.857),
                       (.182, 13.993), (.068, 14.095), (.068, 15.572)], 12)
    for angle in (0, 90, 180, 270):
        s.local(yaw=angle).fan((0, -.643, 14.704), .53, .485, n=7, bed=.143)


def cupola(s):
    dome = [(3.711, 17.053), (3.726, 17.186), (3.375, 17.404), (3.224, 17.638),
            (3.164, 18.592), (3.043, 19.071), (2.779, 19.643), (2.358, 20.181),
            (1.666, 20.722), (1.139, 20.933), (.834, 21.144), (.729, 21.432)]
    r, z = np.array(dome).T
    a = np.linspace(0, TAU, 33)
    radial = np.column_stack((np.cos(a), np.sin(a), a*0))
    p = r[:, None, None]*radial + z[:, None, None]*Z
    # Rolled seams lead from the drum to the finial. The spire repeats the same
    # copper, shell and sun sequence at the scale of a ship's compass needle.
    s.grid("patina", p)
    s.flat("patina", p[0, -1:0:-1])
    for i in range(8):
        meridian = s.local(yaw=45*i)
        meridian.pipe("bronze", np.column_stack((r, r*0, z)), .058, 5, up=Y)
    s.lathe("gilt", [(3.228, 17.686), (3.262, 17.721), (3.246, 17.825)], 32)
    s.lathe("bronze", [(.814, 21.427), (.856, 21.579), (.648, 21.689),
                        (.53, 22.246), (.776, 22.328), (.684, 22.48), (.162, 23.271)], 16)
    s.lathe("gilt", [(.147, 23.266), (.304, 23.386), (.326, 23.607),
                     (.264, 23.756), (.104, 23.829), (.021, 24.624)], 12)
    for face in (0, 90, 180, 270):
        shell = s.local(yaw=face).local((0, -3.152, 17.927))
        shell.gem("gilt", (0, 0, 0), .421, .481, .097)
        shell.gem("verde", (0, -.028, 0), .282, .344, .106)


def geometry():
    s = Atelier()
    tower(s)
    belfry(s)
    tide_bell(s)
    cupola(s)
    # Keep the exposed shelves and remove the matching internal faces.
    s.join_plane(2, 0., 1.3, 15.336, direction=-1)
    s.join_plane(2, 10.82, 16.671, 17.053, direction=1)
    s.join_plane(2, 6.73, 15.365)
    s.contact(strength=.53)
    return s


def build(p):
    return geometry().finish("pavilion", [("base", (0, 0, 5.62), (7.55, 7.55, 11.24))])
