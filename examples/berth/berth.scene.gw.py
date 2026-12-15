"""Meridian Anchorage. Open dry dock, six channel gates and outer stations."""
from greenware import Scene
from channel import placements, SUN

PARAMS = {}


def build(p):
    scene = Scene("berth")
    scene.environment(sky=(.013,.029,.078), sun=SUN,
                      sun_color=(1.,.828,.627), sun_strength=1.62)
    for name,key,at,yaw in placements():
        scene.place(scene.asset(name+".gw.py"), key=key, at=at, turn=yaw)
    return scene
