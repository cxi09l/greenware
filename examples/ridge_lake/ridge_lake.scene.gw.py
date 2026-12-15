"""A hillside refuge, a footpath to its door and a grove planted around the water."""
from greenware import Scene
from valley import PORCH, BASE, grove, hillside

PARAMS = {"seed": 8, "trees": 31, "paint": "#ae472a", "mist": 46.}


def build(p):
    scene = Scene("ridge_lake")
    scene.environment(sky=(.52, .72, .88), sun=(-.8, -.55, .86), sun_strength=1.28,
                      sun_color=(1., .79, .56), fog=(.66, .8, .9), fog_distance=p.mist)
    field = hillside(p.seed)
    scene.place(scene.asset("ground.gw.py"), key="valley", params={"seed": p.seed})
    field.place(scene, scene.asset("refuge.gw.py"), at=PORCH, key="shelter", params={"paint": p.paint},
                footprint=BASE, max_gap=.005)
    plan = grove(field, p.trees)
    if plan.missing:
        raise ValueError(f"No dry, separated site for {plan.missing} trees. Ask for fewer trees.")
    spruce = scene.asset("spruce.gw.py")
    for candidate in plan.accepted:
        i = int(candidate.key.split("_")[-1])
        scene.place(spruce, key=candidate.key, at=candidate.at, turn=candidate.turn, params={"height": (4., 5.6)[i%2]})
    return scene
