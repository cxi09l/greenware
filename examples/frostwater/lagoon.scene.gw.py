"""Frost water, first light. The trail crosses the narrowest part of the tarn."""
from math import cos, sin, pi
from greenware import Scene
from survey import DECK, SPAN, TREES, survey, verify, reed_sites


# 0 m is the first-frost shoreline, 0.12 m is the high-water mark.
PARAMS = {"water_level": 0.0}


def reed_foot(g, x, y):
    # The outer blade roots reach 147 mm from the axis. Seat the whole rosette.
    rim = (g.at(x+.17*cos(i*pi/8), y+.17*sin(i*pi/8)).z for i in range(16))
    return max(.043, g.at(x, y).z-min(rim)+.009)


def build(p):
    g = survey(p.water_level)
    verify(g, p.water_level)
    scene = Scene("lagoon")
    scene.environment(sky=(.19, .50, .76), sun=(.82, .54, .23),
                      sun_color=(1., .664, .388), sun_strength=1.36,
                      fog=(.83, .702, .66), fog_distance=43.)
    scene.place(scene.asset("lakebed.gw.py"), key="moraines", params={"water_level": p.water_level})
    scene.place(scene.asset("cirque.gw.py"), key="high_country")
    scene.place(scene.asset("bridge.gw.py"), at=(0., 0., DECK),
                params={"span": SPAN}, key="crossing")
    tree = scene.asset("tamarack.gw.py")
    for name, x, y, turn, season in TREES:
        # Bury the foot enough for the last few centimetres of each root to meet soil.
        g.place(scene, tree, at=(x, y), turn=turn, foot=.047,
                params={"season": season}, key="larch_"+name)
    reed = scene.asset("reed.gw.py")
    for name, x, y, turn in reed_sites(g, p.water_level):
        g.place(scene, reed, at=(x, y), turn=turn, foot=reed_foot(g, x, y), dry=False,
                params={"dragonfly": name == "rider"}, key="reeds_"+name)
    scene.targets(draw_calls=105, triangles=190_000)
    return scene
