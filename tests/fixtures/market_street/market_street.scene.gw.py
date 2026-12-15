"""The review's market street as a scene: a road, a house and a street lamp, each built once and placed where the
merged program (market_street.gw.py) draws them."""
from greenware import Scene

PARAMS = {"houses": 8, "lamps": 12, "spacing": 8.0}


def build(p):
    scene = Scene("market_street")
    length = p.houses / 2 * p.spacing
    road, house, lamp = scene.asset("road.gw.py"), scene.asset("house.gw.py"), scene.asset("street_lamp.gw.py")
    scene.place(road, params={"length": length + 8})
    for i in range(p.houses):
        side = -1 if i % 2 else 1
        scene.place(house, at=(side * 9.0, (i // 2) * p.spacing - length / 2 + 4, 0))
    for i in range(p.lamps):
        side = -1 if i % 2 else 1
        scene.place(lamp, at=(side * 5.0, (i // 2) * (length / (p.lamps / 2)) - length / 2 + 2, 0))
    return scene
