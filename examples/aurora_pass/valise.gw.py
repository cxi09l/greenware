"""Twin belt overnight case sized for the trolley's half-bed socket."""
from greenware import box, sweep, geom
from passwork import Shop, GOLD, CREAM, RED, INK

PARAMS = {"shell":"#CC5A33"}


def build(p):
    w=Shop("valise",metal=True)
    hide = "#583329"
    w.rect("leather",p.shell,(.538,.306,.304),(0,0,.16),b=.024)
    w.rect("welt",hide,(.543,.310,.024),(0,0,.227),b=.005)
    for s in (-1,1):
        x=s*.163
        for y in (-.107,.107):
            w.rect("pads",hide,(.056,.042,.032),(x,y,.016),b=.006)
        w.rect("belts",hide,(.047,.317,.312),(x,0,.161),b=.006)
        w.rect("buckles",GOLD,(.055,.014,.058),(x,-.162,.224),"cast",b=.004)
        w.rect("keeper",hide,(.028,.014,.033),(x,-.166,.224))
        w.rect("corners",hide,(.051,.066,.073),(s*.249,-.128,.049),b=.011)
        w.rect("clasps",GOLD,(.034,.045,.013),(s*.076,0,.316),"cast")
    grip = geom.rounded_path([(-.076,0,.32),(-.076,0,.373),(.076,0,.373),(.076,0,.32)],
                             radius=.024,steps=3)
    w.put("grip",hide,sweep((.019,.02),grip))
    w.rect("destination",CREAM,(.122,.01,.071),(-.041,-.154,.115),turn=(0,-11,0))
    w.rect("seal",RED,(.036,.011,.036),(-.066,-.157,.11),turn=(0,34,0))
    w.a.collider(box(.545,.322,.316),name="luggage",at=(0,-.007,.158))
    return w.a
