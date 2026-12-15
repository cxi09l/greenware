"""The Pump Vault. Repeated stations, removable walls and fitted machinery."""
from greenware import Scene

from survey import structures


def build(p):
    scene = Scene("pumpvault")
    scene.environment(sky=(.23, .317, .418), sun=(.211, -.145, .964),
                      sun_color=(.883, .946, 1.), sun_strength=1.14)
    for name, key, at, yaw in structures():
        scene.place(scene.asset(name+".gw.py"), key=key, at=at, turn=yaw)
    return scene
