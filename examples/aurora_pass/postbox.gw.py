"""Pillar box on the mountain line. A sealed letter still peeks from the brass mouth."""
from greenware import box, cylinder, ellipsoid, revolve
from passwork import Shop, INK, GOLD, CREAM

BODY = "#B52F35"
TRIM = "#711F33"


def build(p):
    w=Shop("postbox",metal=True)
    w.put("pillar",INK,revolve([(0,0),(.223,0),(.223,.058),(.201,.083),(.183,.124),(.177,.313),
                (.196,.338),(.196,.36),(0,.36)],sides=16),mat="cast")
    w.rod("box",BODY,.18,.338,1.167,n=16)
    for r,z,h,tint in [(.194,.347,.022,GOLD),(.19,.913,.026,TRIM),(.196,1.117,.025,GOLD)]:
        w.rod("beads",tint,r,z,z+h,n=16)
    w.put("lid",BODY,revolve([(0,0),(.227,0),(.236,.03),(.232,.052),(.201,.06),
               (.144,.119),(.089,.134),(.03,.152),(0,.154)],sides=16),(0,0,1.139),"cast")
    w.put("ice","#E8F1FF",ellipsoid(.219,.223,.109,rings=5,segments=12),(.005,.01,1.232))
    w.rect("door",TRIM,(.224,.059,.463),(0,-.154,.635),"cast",b=.014)
    w.rect("panel",BODY,(.201,.026,.431),(0,-.182,.635),"cast",b=.008)
    w.rect("slot",GOLD,(.301,.086,.113),(0,-.15,1.028),"cast",b=.014)
    w.rect("throat",INK,(.256,.022,.058),(0,-.191,1.028),"cast",b=.007)
    w.rect("visor",TRIM,(.324,.15,.036),(0,-.189,1.088),"cast",b=.008,turn=(8,0,0))
    # A cream envelope, tilted outwards from the slot with its wax seal.
    w.rect("letter",CREAM,(.197,.013,.121),(.012,-.228,.985),b=.003,turn=(-35,0,5))
    w.put("wax","#C9242E",cylinder(.023,.008,axis="-y",sides=10),
          (.012,-.234,.986),"cast",turn=(-35,0,5))
    # Gold wing emblem above the collection plate, in the shape of the mail itself.
    w.rect("label",GOLD,(.158,.014,.094),(0,-.198,.777),"cast",b=.005)
    w.face("folds",TRIM,[(-.074,.820),(0,.775),(.074,.820),
                         (.074,.810),(0,.765),(-.074,.810)],-.201,.008,"paint")
    w.rect("pickups",CREAM,(.139,.014,.119),(0,-.199,.594),b=.005)
    for i,width in enumerate([.104,.081,.092,.064]):
        w.rect("lines",INK,(width,.006,.009),(0,-.208,.632-.024*i))
    w.a.collider(box(.378,.378,1.28),name="iron_post",at=(0,0,.64))
    return w.a
