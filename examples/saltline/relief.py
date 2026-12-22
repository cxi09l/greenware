"""Rest-shape relief over the sculpted body: hips, shoulders, arms, core and legs.

Each pass reads millimetres in a Y-up frame with +Z forward, the frame the
shape tables were drawn in. relief() converts from and back to the asset's
Z-up frame with -Y forward.
"""
import numpy as np


def ease(v):
    t = np.clip(v, 0, 1)
    return t*t*(3-2*t)


def bell(t):
    return np.exp(-t*t)


def g(a, b):
    return np.exp(-a*a-b*b)


def body(P, M, f):
    """Hips, shoulders, upper arms, core and thighs."""
    x, y, z = P.T
    H, S, K, A = M['hips'][2], M['left_upper_arm'][2], M['left_lower_leg'][2], M['left_upper_arm'][0]
    W = M['left_hand'][0]
    u, t = np.abs(x), y-H
    back, front, side = ease((-z-12)/72), ease((z-14)/62), ease((u-64)/77)
    dx = np.zeros_like(x); dy = np.zeros_like(x); dz = np.zeros_like(x)

    m = (t > -286) & (t < 235)
    win = m*ease((t+286)/64)*ease((235-t)/68)
    dx += win*side*((6 if f else 5)*bell((t-52)/53)-(3.3 if f else 2.6)*bell((t-154)/56)
                       +(8 if f else 4)*bell((t+64)/89)*(1-.47*front)-(2 if f else 3)*bell((t+142)/56))
    seat_mass = g((u-80-.21*t)/(68 if f else 60), (t+23)/(74 if f else 66))
    hip_mass = g((u-122)/45, (t-40)/55)
    saddle = g((u-72)/62, (t+94-.0027*(u-53)**2)/14)
    central = g(x/15, (t+22)/69)
    dz -= win*back*((11 if f else 12)*seat_mass+(6 if f else 5)*hip_mass+(5.8 if f else 4)*g((u-79)/74, (t+66)/42)
                    -(4.6 if f else 4)*saddle-(12 if f else 11)*central-3*g((u-41)/18, (t-75)/20))
    dz += win*front*((3.9 if f else 2.2)*g((u-97)/27, (t-60)/25)
                     -2.6*g((u-76)/48, (t+35-.72*(u-50))/17)+3.5*g(x/72, (t-13)/62))

    w = y-S
    m = (w > -325) & (w < 160) & (u < A+178)
    fade = m*ease((A+178-u)/48)*ease((w+325)/53)*ease((159-w)/60)
    chest = g((u-(62 if f else 122))/(55 if f else 101), (w+(107 if f else 93)-.12*(u-110))/(67 if f else 58))
    chest_edge = g((u-(A-71))/54, (w+64-.56*(u-A+71))/24)
    cap = g((u-A-6)/(63 if f else 91), (w-19)/(44 if f else 66))
    crease = g((u-A+12)/29, (w+19+.64*(u-A+12))/52)
    dz += fade*front*((1.9 if f else 10)*chest+(1.5 if f else 8)*chest_edge+(1.8 if f else 9)*cap-(1 if f else 5.6)*crease)
    dy += fade*ease((w-5)/44)*(3 if f else 9)*cap
    dz -= fade*back*((3 if f else 9)*g((u-A*.57)/(A*.29), (w+57-.36*(u-A*.55))/91)
                     +(2.2 if f else 8)*g((u-A*.63)/69, (w+165)/134))
    if not f:
        dy += fade*ease((w-41)/46)*10*g((u-116)/77, (w-92+.29*(u-110))/56)
        dz += fade*front*(3.2*g((u-109)/93, (w+149-.0022*(u-92)**2)/19)-4.4*g((u-11)/15, (w+80)/59))

    m = (u > A+18) & (u < W-76) & (np.abs(w) < 122)
    arm = m*ease((u-A-18)/61)*ease((W-u-76)/70)
    arm_front, arm_back = bell((u-A-129)/82), bell((u-A-114)/102)
    arm_under = g((u-A-159)/69, (w+22)/20)
    dz += arm*(front*((3 if f else 12)*arm_front-(1 if f else 4.2)*arm_under)-(3 if f else 10)*back*arm_back)
    dy += arm*((2 if f else 6)*arm_front*ease((w+6)/55)-(2 if f else 8)*arm_back*ease(-w/51))

    if not f:
        m = (t > 74) & (y < S-90) & (u < 200)
        fade = m*ease((t-74)/43)*ease((S-y-90)/121)
        core = t-(S-H)*.253
        front_plane = bell((u-35)/31)*bell((core-97)/154)
        dz += fade*(front*(5.1*front_plane-1.8*bell(u/12)-3.3*g((u-73)/17, (core-43)/140)
                           +4.7*g((u-105)/30, (core-52+.72*(u-88))/99))
                    -back*5.1*g((u-59)/36, (core-55)/150))

    m = (y > K-325) & (t < -64)
    ankle, thigh = M['left_foot'][0], M['left_upper_leg'][0]+20
    scale = .48 if f else 1
    sweep = g((u-thigh-45-.052*(y-K-200))/48, (t+198)/138)
    tear = g((u-ankle+42)/35, (y-K-95)/77)
    outer, inner = g((u-ankle-17)/29, (y-K+127)/76), g((u-ankle+25)/35, (y-K+154)/80)
    fade = m*ease((-t-64)/72)*ease((y-K+325)/60)
    dx += scale*fade*(8*sweep+4*outer-3*inner)
    dz += scale*fade*(front*(7*sweep+6.7*tear-2.3*g((u-thigh+3)/12, (t+219)/96))
                      -back*(7.3*inner+6*outer-3.2*g((u-ankle+3)/10, (y-K+152)/85)
                             +5*g((u-thigh-7)/53, (t+181)/116)))
    return np.column_stack([np.sign(x+1e-9)*dx, dy, dz])


def limbs(P, current, M, f):
    """Second pass on arms, legs and the front of the hip."""
    x, y, z = P.T
    S, A, E = M['left_upper_arm'][2], M['left_upper_arm'][0], M['left_lower_arm'][0]
    H, K, X, F = M['hips'][2], M['left_lower_leg'][2], M['left_lower_leg'][0], M['left_foot'][0]
    u, t, v, q = np.abs(x), y-H, y-S, y-K
    front, back = ease((z-1)/63), ease((-z-4)/53)
    arm = (u-A)/(E-A)
    dx = np.zeros_like(x); dy = np.zeros_like(x); dz = np.zeros_like(x)

    m = (arm > 0) & (arm < 1.26) & (np.abs(v) < 122)
    weight = m*ease(arm/.236)*ease((1.02-arm)/.245)
    taper = bell((arm-.565)/.285)
    if f:
        rear_shape = bell((arm-.53-.0018*v)/.292)
        fore = bell((arm-.562+.0014*v)/.245)
        dz -= weight*current*(.046+.151*rear_shape*ease((-z+14)/42)+.124*fore*ease((z+14)/42))
        dy -= weight*(v+4)*(.053+.098*taper)
        dy += m*2.1*ease((v-8)/36)*bell((arm-.29)/.161)
        dz -= m*1.1*back*g((arm-.31)/.17, (v-16)/23)
        dz += m*.8*front*g((arm-.49)/.17, (v+4)/25)
    else:
        inner_side, outer_side = g((v+34)/30, (arm-.494)/.275), g((v-29)/35, (arm-.40)/.25)
        arm_end = g((v-5)/21, (arm-.752)/.17)
        channel = g((v+7+25*(arm-.48))/11, (arm-.49)/.225)
        dz -= weight*back*(6.4*inner_side+7.2*outer_side-3.4*channel-4.2*arm_end)
        dz += weight*front*(6.6*g((arm-.55)/.208, (v+2)/41)-4.6*g((arm-.786)/.087, (v+2)/46)
                            -2.9*g((arm-.57)/.23, (v-33)/12))
        dy += weight*(3.2*ease((v-15)/52)*taper-1.6*ease(-v/45)*bell((arm-.33)/.23))
    dy += m*(1.6 if f else 3.8)*g((arm-1.041)/.118, (v-34)/24)

    m = (t < -.1) & (y > 125) & (u > 12)
    kneeX = X-.075*q
    mid, unit = u-kneeX, (1 if f else .94)
    cut = m*ease((-t-52)/81)*ease((u-12)/38)*ease((y-125)/48)
    outer_side, inner_fade = ease((mid+9)/55), ease((9-mid)/50)
    front_plane = g((mid-3+.072*(q-224))/34, (q-224)/141)
    outer_plane = g((mid-44-.076*(q-173))/43, (q-208)/136)
    inner_plane = g((mid+29-.09*(q-69))/26, (q-79)/62)
    edge = g((mid-27-.035*q)/15, (q-151)/97)
    high = g((mid-13)/57, (q-292)/134)
    knee, strap = g((u-X)/24, (q-5)/29), g((u-X)/17, (q+27)/33)
    rim = g((np.abs(u-X)-28)/10, (q-5)/32)
    a = np.clip((K-y)/(K-M['left_foot'][2]), 0, 1)
    c = u-(X+(F-X)*a)
    inner, outer = g((c+23-.055*(q+145))/28, (q+147)/79), g((c-21)/25, (q+112)/71)
    gap = g((c+1+.056*(q+145))/10, (q+121)/79)
    shin = g((c-7-.028*(q+172))/16, (q+170)/132)
    heel, deep = g(c/11, (q+301)/93), g((np.abs(c)-17)/19, (q+216)/68)
    dx += cut*unit*(outer_side*(6.5*bell((q-240)/119)-3.6*bell((q-32)/52))-inner_fade*4.3*bell((q-89)/58)
                    +3.6*outer-4.7*inner+1.9*bell((q+99)/78)*ease((c-8)/29)-2.5*np.tanh(c/18)*bell((q+299)/64))
    dz += cut*unit*(front*(6.7*front_plane+3.6*high+5.2*outer_plane+5.7*inner_plane-2.8*edge+5.5*knee+2.4*strap-2.6*rim+3.7*shin)
                    -back*(7.5*inner+5.2*outer-3.6*gap+4.2*deep+3.5*heel+5.5*g((mid-34)/29, (q-215)/131)
                           +3*g((mid+22)/22, (q-206)/119)-2.5*g((mid-5)/15, (q-151)/111)-4.5*g((u-X)/34, (q+1)/29)))

    m = np.abs(t) < 164
    a = m*ease((u-12)/39)*ease((147-u)/54)*front
    fold = t+48-.76*(u-42)-.0015*(u-61)**2
    dz += a*(2.2*bell((fold+51)/47)+2.1*bell((fold-43)/38)-1.45*bell(fold/24))
    dx += m*2.1*ease((u-78)/72)*bell((t-12)/88)
    return np.column_stack([np.sign(x+1e-9)*dx, dy, dz])


def contour(P, M, f):
    """Long contours of the arms and legs."""
    x, y, z = P.T
    A, E, W = M['left_upper_arm'][0], M['left_lower_arm'][0], M['left_hand'][0]
    S, K, H = M['left_upper_arm'][2], M['left_lower_leg'][2], M['hips'][2]
    u, v, t = np.abs(x), y-S, y-H
    d = u-A
    front, back = ease((z+4)/65), ease((4-z)/69)
    peak = lambda s, c, w: bell((s-c)/w)
    dx = np.zeros_like(x); dy = np.zeros_like(x); dz = np.zeros_like(x)

    m = (np.abs(v) < 193) & (u > A-137) & (u < W-68)
    weight = m*ease((d+137)/61)*ease((W-u-68)/91)*ease((193-np.abs(v))/62)
    spanFront, rim = peak(d, 59, 39)*peak(v, 12, 55), peak(d, -5, 48)*peak(v, 38, 39)
    dz += weight*front*((3.8 if f else 10.8)*spanFront-(1.3 if f else 3.8)*rim)
    cap = g((d-29)/(55 if f else 78), (v-14)/(48 if f else 69))
    belly = peak(d, 142 if f else 157, 56 if f else 64)
    outer, inner = ease((v-1)/37), ease((-v-2)/37)
    dy += weight*inner*((7.9 if f else 15)*belly-(1.4 if f else 4.1)*peak(d, 101, 53)-3.3*peak(d, 207, 44))
    dy += weight*outer*((3.1 if f else 3.5)*peak(d, 135, 61)-(1 if f else 3)*peak(d, 217, 46))
    dz += weight*back*((2 if f else 8)*peak(d, 145, 63)-(1 if f else 3)*peak(d, 184, 53))
    dz += weight*front*(-(1.6 if f else 6)*peak(d, 121, 59)+(1.3 if f else 4.2)*peak(d, 179, 46))
    wing = g((d-54+.32*v)/(35 if f else 42), (v-29)/(33 if f else 52))
    split = g((d-1.1*v-37)/(16 if f else 21), (v+12)/(39 if f else 53))
    blade = g((d+46)/(59 if f else 81), (v+27)/58)
    slope = g((d+80)/(50 if f else 66), (v-47+.31*(d+72))/34)
    dy += weight*outer*((6.1 if f else 5)*slope+2.8*cap+(1.2 if f else 3.8)*wing-2.1*peak(d, 88, 27))
    dz += weight*(front*((1.8 if f else 6.2)*cap+(1.6 if f else 4)*wing-(1.7 if f else 2.6)*split)
                  -back*((2 if f else 6.2)*wing+(3.3 if f else 5.8)*blade-3.1*split))
    a = u-E
    envelope = peak(a, 72, 63)
    dy -= weight*(v-2)*envelope*(.051 if f else .026)
    dz -= weight*z*envelope*(.061 if f else .037)
    dz += weight*back*(1.9 if f else 2.4)*g(a/38, (v+4)/31)

    m = (y > 134) & (t < -41) & (u > 8)
    factor = m*ease((-t-41)/105)*ease((y-134)/52)*ease((u-8)/39)
    height = y-K
    side = u-M['left_lower_leg'][0]+.07*height
    outside, inside = ease((side-1)/51), ease((-side-1)/45)
    middle = peak(t, -226, 110)
    dx += factor*(outside*((-8 if f else -4)*middle-(3 if f else 6)*peak(height, 130, 65))
                  +inside*((2 if f else 3)*peak(t, -165, 76)-(4 if f else 5)*peak(height, 172, 84)))
    outer_plane = g((side-34+.05*height)/49, (height-179)/132)
    inner_side, crease = g((side+23)/26, (height-67)/51), g((side-5)/25, (height-43)/24)
    dz += factor*(front*(-(10 if f else 6.1)*middle+(2 if f else 4.7)*outer_plane+(1.3 if f else 3.6)*inner_side-2.2*crease)
                  +back*((9.6 if f else 6.2)*peak(t, -224, 103)+3.5*peak(height, 181, 65)))
    high = ease((-height-13)/59)
    dx += factor*high*(1 if f else 1.19)*(outside*(3.4*peak(height, -118, 68)-2.9*peak(height, -248, 92))
                                         -inside*(3.2*peak(height, -166, 69)-1.7*peak(height, -258, 71)))
    dz -= factor*back*high*(1 if f else 1.52)*(3.1*peak(height, -139, 73)-4.4*peak(height, -256, 67))
    return np.column_stack([np.sign(x+1e-9)*dx, dy, dz])


def chest(P, amount=1.):
    """Afterglow's chest shape under her clothes, in rest millimetres."""
    x, y, z = P.T
    u, d = np.abs(x), y-1244.66
    m = (z >= 21) & (y >= 1130) & (y <= 1380) & (u <= 171) & (d >= -112) & (d <= 132)
    q = u-74-.047*d
    taper = ease((z-21)/58)*ease((171-u)/34)*ease((d+112)/50)*ease((132-d)/70)
    height = np.where(d < 0, 68, 89)
    volume = np.exp(-(q*q/5350+(d+4)**2/height**2))
    side = np.exp(-(((u-121)/39)**2+((d+2)/71)**2))
    base = ease(u/34)
    growth = m*amount*taper
    return np.column_stack([np.sign(x+1e-9)*growth*(6.6*side-.98*volume*base*ease((80-u)/37)),
                            -growth*(5.4+1.4*ease(-d/41))*volume*(.14+.86*base),
                            growth*volume*(8.4+18.6*ease(u/48))])


def torso(P):
    """Afterglow's waist to shoulder transition."""
    x, y, z = P.T
    u = np.abs(x)
    m = (y >= 1030) & (y <= 1480) & (u <= 335)
    height = ease((y-1030)/184)*(.25+.75*ease((y-1102)/139))*ease((1372-y)/115)
    seat = 1-ease((z-8)/94)*ease((y-1152)/55)
    flank = ease((u-12)/122)*(.62+.38*seat)*ease((210-u)/68)
    rear, front = ease((-z-6)/50), ease((z-4)/45)
    depth, edge = ease(np.abs(z)/65), ease((204-u)/55)
    dx = 21.7*height*flank
    dz = np.sign(z+1e-9)*4.8*height*depth*seat*edge
    w, d = y-1362, u-178
    cap = ease((w+127)/63)*ease((115-w)/42)*ease((335-u)/102)
    upper = bell((w-31)/61)*bell((d+54)/91)
    high = ease((w-1)/38)
    fan = bell((d+47)/64)*bell((w+24-.31*d)/32)
    slope = bell((d+88)/58)*bell((w-57+.34*(d+80))/31)
    outer = bell((d-30)/65)
    dx = dx+cap*(8.6*upper*ease((u-24)/82)+3.7*bell((d+12)/68)*bell((w+12)/54))
    dy = cap*(high*(4.8*slope-5.7*outer-1.6*bell((d+30)/30))-4.9*bell((d+25)/51)*bell((w+40)/32))
    dz = dz+cap*(front*(5.8*fan-3.4*bell((d+4+.41*w)/22)*bell((w+4)/36)+2.7*bell((d+78)/58)*bell((w-18-.08*d)/16))
                 -rear*(3.9*bell((d+57)/62)*bell((w+9)/56)+2.2*outer*bell(w/43)))
    return m[:, None]*np.column_stack([np.sign(x+1e-9)*dx, dy, dz])


def relief(verts, M, f):
    """verts: (n, 3) mm in the asset frame. Returns the relieved copy."""
    P = np.column_stack([verts[:, 0], verts[:, 2], -verts[:, 1]])
    out = P+body(P, M, f)
    out += limbs(P, out[:, 2], M, f)
    out += contour(P, M, f)
    if f:
        out += chest(P)+torso(P)
    return np.column_stack([out[:, 0], -out[:, 2], out[:, 1]])
