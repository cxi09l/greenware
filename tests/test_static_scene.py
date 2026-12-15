"""The scene comparison needs a real reopened Unreal map, including the native centimetre frame."""
import copy
import json
from pathlib import Path

import numpy as np

from greenware.draw.mesh import place
from greenware.matrix.placements import compare_placements, for_matrix
from greenware.ops.scene_ops import _held
from helpers import three_ways as tw
from test_scene_ops import FOLDER, SCENE, good, street  # noqa: F401


def test_changed_saved_component_mesh_and_transform_are_detected(street):
    good(tw.sdk("build", program=SCENE))
    held = for_matrix(_held(FOLDER, "market_street"))
    side = held.sidecar["scene"]
    frame = np.diag([1., -1., 1., 1.])
    saved = {"asset": held.asset, "map": "/Game/Street", "actor": "actor", "saved_pid": 125,
             "reopened_pid": 187, "placements": [], "instances": []}
    for index, asset in enumerate(side["assets"]):
        saved["instances"].append({"component": f"C{index}", "instances": asset["placed"], "asset": index,
                                   "triangles": [asset["triangles"]], "mesh": asset["bundle"]})
    for i, p in enumerate(side["placements"]):
        n = p["asset"]
        asset = side["assets"][n]
        world = frame @ place(p["at"], p["turn"]) @ frame
        world[:3, 3] *= 100.
        saved["placements"].append({"name": f"{asset['asset']}.{i}", "world": world.tolist(), "node": p["node"],
                                    "geometry": [10 + n], "rigs": [], "meshes": [n], "triangles": asset["triangles"]})
    assert not compare_placements("unreal", saved, held)[0]
    for bad in ("same_editor", "component", "mesh", "moved", "mirrored", "split"):
        attempt = copy.deepcopy(saved)
        instances, rows = attempt["instances"], attempt["placements"]
        if bad == "same_editor":
            attempt["reopened_pid"] = 125
        elif bad == "component":
            instances[1]["instances"] += 1
        elif bad == "mesh":
            instances[1]["mesh"] = instances[2]["mesh"]
        elif bad == "moved":
            rows[1]["world"][2][3] += .03
        elif bad == "mirrored":
            rows[1]["world"][1][1] = -1.
        elif bad == "split":
            rows[1]["geometry"] = [99]
        assert compare_placements("unreal", attempt, held)[0], bad


def test_unreal_names_a_real_asset_and_recovers_from_a_moving_scene(workspace):
    file = Path("line.scene.gw.py")
    file.write_text('''from greenware import Scene

def build(p):
    s = Scene("line")
    s.place(s.asset("programs/cabinet.gw.py"))
    return s
''', encoding="utf8")
    built = tw.sdk("build", program=str(file))
    assert "bundle" in built, built
    folder = Path(built["bundle"])
    err = tw.every_route("matrix", bundle=str(folder), engines=["unreal"])["error"]
    assert "static" in err["message"] and "assets/cabinet" in err["next"]
    assert json.loads((folder / "assets/cabinet/cabinet.gw.json").read_bytes())["joints"]
    assert not (folder / "matrix").exists()
