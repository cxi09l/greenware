"""Aurora Pass, platform three. The station approaches from the right, the train from the east."""
from math import sin, cos, radians
from greenware import Scene, declare
from passgrade import pass_ground

PARAMS = {
    "trolley_yaw": declare.number(48,27,62,unit="deg",describe="Swivel trolley and cargo together"),
    "mist": declare.number(23,18,95,unit="m",describe="Suggested distance to the fog bank"),
}


def build(p):
    scene=Scene("summit")
    scene.environment(sky=(.113,.139,.34),sun=(-.86,-1.,.27),sun_color=(1.,.56,.30),
                      sun_strength=.70,fog=(.39,.45,.68),fog_distance=p.mist)
    models = {}
    def place(model,key,x,y,z=0,yaw=0,params=None):
        if model not in models:
            models[model] = scene.asset(model+".gw.py")
        scene.place(models[model],key=key,at=(x,y,z),turn=yaw,params=params)

    place("moraine","pass",0,0)
    place("platform","platform_three",0,0)
    place("shelter","arrival_hall",-1.84,1.35)
    place("porter","milo",1.00,-.496,yaw=14)

    x,y,yaw = -.403,-.289,p.trolley_yaw
    place("trolley","delivery",x,y,yaw=yaw)
    # Runtime positions of the two level half-bed sockets, in trolley local coordinates.
    for name,dy,tint in [("morning_case",-.274,"#CE5C39"),("overnight_case",.136,"#D59739")]:
        theta = radians(yaw)
        place("valise",name,x-dy*sin(theta),y+dy*cos(theta),.318,yaw,{"shell":tint})
    place("pass_sign","station_name",2.58,1.534)
    place("beacon","west_lamp",-4.279,.81)
    place("beacon","east_lamp",3.776,1.093)
    for key,x,y in [("west_flowers",-3.989,.302),("end_flowers",1.531,1.008),
                    ("east_flowers",2.58,1.418),("trail_flowers",5.325,1.601)]:
        place("flower_box",key,x,y,yaw=180 if key=="end_flowers" else 0)
    ground=pass_ground()
    for i,(x,y,h) in enumerate([
            (-7.6,2.9,3.7),(-7.18,4.41,2.4),(-4.64,3.58,3.7),(-5.51,5.76,2.4),
            (-3.48,5.,2.4),(-1.985,5.39,3.7),(1.61,5.86,2.4),(.99,7.37,2.4),
            (3.19,4.56,2.4),(4.92,7.07,3.7),(5.83,6.81,2.4),
            (6.84,3.39,3.7),(7.84,4.18,2.4),(7.81,8.47,2.4)]):
        place("larch","larch_%02d"%i,x,y,ground.at(x,y).z,(53*i)%360,{"height":h})

    # The existing 28 keyed placements retain their frames. The powder is an overlay.
    place("snowbanks","windblown_snow",0,0)
    place("postbox","last_collection",-3.544,.955,yaw=18)
    scene.targets(draw_calls=80,triangles=115000)
    return scene
