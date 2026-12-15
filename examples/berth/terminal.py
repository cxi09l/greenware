"""The arrivals concourse and its smaller counterparts on the outer channel."""
from math import sin, cos
from pressworks import X, Y, Z, TAU


def terrace(k, radius, bays, decks, seed):
    r = radius
    k.spool("carbon",[(r*.52,-37),(r*.91,-21),(r,-10),(r,-1),(r*.925,8)], bays*2)
    k.spool("enamel",[(r*.833,-24),(r*1.024,-13),(r*1.016,-6),(r*.962,-3)], bays*2)
    k.spool("gilding",[(r*1.007,-6),(r*1.013,-2),(r*.98,.4)], bays*2)
    arc = radius*.875
    crown = decks*8+4
    k.spool("glacier", [(arc,0),(arc,crown)], bays, at=(0,0,0))
    k.spool("ivory",[(arc*.92,crown-.5),(r*.965,crown+3),
                     (r*.949,crown+7),(r*.717,crown+15),(r*.48,crown+17)], bays*2)
    k.spool("gilding",[(r*.885,crown+8),(r*.895,crown+12)], bays*2)
    span = arc*sin(TAU/(2*bays))*2
    for j in range(bays):
        a = (j+.5)*TAU/bays
        u,v = X*cos(a)+Y*sin(a), -X*sin(a)+Y*cos(a)
        q = k.local(u*(arc*cos(TAU/(2*bays))), axes=(v,Z,u))
        lights = [(span*i/5,5+deck*8,.65) for i in range(-2,3) for deck in range(decks)
                  if (seed + 29*j + 7*deck + 3*i)%19 not in (1,2,4,9,12)]
        q.bars("filament", lights, (span*.139,3.25,1.82))
        q.block("gilding",(span*.5,crown*.5,2.8), (2.6,crown+5,7.5))
        if j%4==0:
            q.block('signal',(0,-3.6, radius*.131), (span*.67,2.8,4))


def needle(k, length, radius):
    w, h = radius, length
    k.spool('carbon', [(w,0),(.77*w,.23*h),(.388*w,.539*h),(.15*w,.792*h),
                       (.046*w,.991*h)], 10)
    k.spool('enamel', [(.995*w,0),(.81*w,.26*h),(.304*w,.693*h)], 10)
    k.spool('gilding', [(.6*w,.48*h),(.482*w,.56*h)], 10)
    k.spool('gilding', [(.2*w,.76*h),(.127*w,.82*h)], 10)
    k.spool('filament',[(.082*w,.957*h),(.042*w,h)], 8)
    for sign in (-1,1):
        blade = k.local(axes=(X,sign*Y,Z))
        blade.spar('ivory', (0,w*.89,h*.019), (0,w*.214,h*.723), w*.31, w*.254, up=X)
        blade.spar('filament', (0,w*.91,h*.079), (0,w*.49,h*.458), w*.115, w*.093, up=X)


def aerial(k, radius):
    """A pointable parabolic receiving surface and its tripod feed."""
    r = radius
    k.spool("enamel",[(.11*r,-.22*r),(.51*r,-.157*r),(.8*r,-.062*r),
                        (r,.095*r),(.975*r,.135*r),(.78*r,.01*r),(.45*r,-.08*r),
                        (.11*r,-.12*r),(.11*r,-.22*r)], 24, caps=False)
    k.spool("gilding",[(.975*r,.068*r),(1.022*r,.106*r),
                         (r,.148*r),(.974*r,.119*r),(.975*r,.068*r)],24,caps=False)
    k.spool("carbon",[(.19*r,-.47*r),(.163*r,-.096*r)],12)
    for i in range(3):
        a = TAU*i/3
        k.spar("alloy",.75*r*(X*cos(a)+Y*sin(a)), (0,0,r*.542), .039*r, .044*r)
    k.spool("gilding",[(.13*r,.43*r),(.084*r,.60*r)],10)
    k.spool("signal",[(.073*r,.589*r),(.054*r,.658*r)],10)
