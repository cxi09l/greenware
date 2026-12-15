"""The zinc troughs, replanted with winterberry branches under fresh snow."""
from greenware import box, loft, ellipsoid, streams
from passwork import Shop, INK, OCEAN, GOLD, rgb


def build(p):
    w=Shop("flower_box")
    w.rect("base",INK,(.79,.316,.075),(0,0,.0375))
    w.put("sides",OCEAN,loft([(.815,.33),(1,.436)],.27),(0,0,.056))
    w.rect("cornice",GOLD,(1.02,.454,.041),(0,0,.297))
    w.rect("compost","#4F393C",(.92,.384,.029),(0,0,.318))
    rng=streams(81)("sprays")
    for i in range(11):
        x=-.43+.86*i/10
        y=rng.uniform(-.12,.12)
        z=rng.uniform(.504,.67)+y*.29
        for k in (-1,1):
            leaf=loft([(.083,.03),(.144,.044),(.014,.008)],rng.uniform(.15,.291))
            w.put("leaves",rgb("#1D6955")*rng.uniform(.6,1.25),leaf,(x,y,.32),
                  turn=(k*rng.uniform(11,39),rng.uniform(-28,28),rng.uniform(-55,55)))
        w.rod("stem","#673B33",.009,.32,z,x,y,"paint",n=4)
        for k in (-1,1):
            w.put("berries","#E43828" if k<0 else "#A8282A",
                  ellipsoid(.035,.035,.036,segments=5,rings=3),(x+.022*k,y,z+.018*k))
    for i in range(5):
        w.put("snow","#EAF3FF",ellipsoid(.155,.223,rng.uniform(.073,.137),segments=8,rings=4),
              ((i-2)*.185,.012,.336))
    w.a.collider(box(1,.428,.34),name="iron_box",at=(0,0,.17))
    return w.a
