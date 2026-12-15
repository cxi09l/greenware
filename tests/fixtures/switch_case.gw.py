"""All of this sign changes. No shared mesh can store the gameplay data."""
from greenware import Asset, box

PARAMS = {"width": .6, "rename": False}


def build(p):
    a = Asset("switch_case")
    a.material("oak", base_color="#963515")
    a.part(box(p.width, .08, .3), group="panel", material="oak", at=(0., 0., .15))
    a.part(box(.2, .08, .2), group="fragment", material="oak", at=(0., .02, .1))
    a.collider(box(.2, .08, .2), name="core", at=(0., 0., .1))
    a.gameplay(surface={"panel": "wood"}, mass_kg=1.7, project={"town": {"number": 37}},
               damage={"whole" if p.rename else "intact": ["panel"], "broken": ["fragment"]})
    return a
