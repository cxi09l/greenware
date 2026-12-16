"""A repeated assembly and a second asset with an independent dependency."""
from greenware import Scene


def build(p):
    scene = Scene("display")
    model = scene.asset("housing.gw.py")
    cuff = scene.asset("cuff.gw.py")
    for i in range(4):
        scene.place(model, key="instrument_"+str(i), at=(0.3*i,0,0))
    scene.place(cuff, key="strap", at=(0,-0.12,0))
    return scene
