"""Dove Wash, just east of the dry lake. Edit runoff for the first rain."""
from greenware import Scene
from wash_land import surface,planting

PARAMS={"runoff":0}

def build(p):
    scene=Scene("dove")
    scene.environment(sky=(.52,.66,.79),sun=(-.83,-.57,.72),
                      sun_color=(1.,.846,.631),sun_strength=1.38,
                      fog=(.84,.74,.62),fog_distance=132.)
    bank=scene.asset("bajada.gw.py")
    works=scene.asset("culvert.gw.py")
    plants={name:scene.asset(name+".gw.py") for name in ("joshua","scrub")}
    scene.place(bank,key="fans",params={"runoff":p.runoff})
    scene.place(works,key="span",at=(0,0,-.35))
    ground=surface(p.runoff)
    for kind,key,xyz,angle,low,high in planting(ground,p.runoff):
        assert .0<low<=high<.28, (key,low,high)
        scene.place(plants[kind],at=xyz,turn=angle,key=key)
    return scene
