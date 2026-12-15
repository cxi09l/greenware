"""Gallery of Tides. Each arcade, column, pavilion and rib is authored once."""
from greenware import Scene, declare
from tides import EXHIBITS
from survey import structures

PARAMS = {
    "exhibits": declare.choice("all", ["none", "lions", "statuary", "all"],
                               describe="Populate the plinths in stages, from bare masonry to the full collection."),
}


def build(p):
    scene = Scene("tides")
    scene.environment(sky=(.36, .493, .687), sun=(1., -.32, .521),
                      sun_color=(1., .845, .624), sun_strength=1.1)
    for model, key, at, yaw in structures():
        scene.place(scene.asset(model+".gw.py"), key=key, at=at, turn=yaw)
    for model, key, at, yaw in EXHIBITS:
        if (p.exhibits == "all" or
                (p.exhibits == "statuary" and model != "armillary") or
                (p.exhibits == "lions" and model == "lion")):
            scene.place(scene.asset(model+".gw.py"), key=key, at=at, turn=yaw)
    return scene
