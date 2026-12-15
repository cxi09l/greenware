"""Save a pair of lanterns, then reopen them without letting an old default override a changed one."""
import json
from pathlib import Path
import sys

import bpy

addon, lit, off, blend, out = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, addon)
from greenware_blender.importer import import_bundle


def amber(coll):
    meshes = [obj.data for obj in coll.objects if obj.type == "MESH"]
    lights = {m for mesh in meshes for m in mesh.materials if m.get("greenware_role") == "amber"}
    mat, = lights
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    return mat, float(bsdf.inputs["Emission Strength"].default_value)


if not Path(blend).exists():
    first = import_bundle(lit)
    first["placed"] = "lit"
    mat = amber(first)[0]
    mat["game"] = "warm"
    second = import_bundle(off)
    second["placed"] = "off"
    assert amber(first)[0] != amber(second)[0]
    bpy.ops.wm.save_as_mainfile(filepath=blend)
else:
    bpy.ops.wm.open_mainfile(filepath=blend)
    placed = {c["placed"]: c for c in bpy.data.collections if "placed" in c}
    lamps = {k: amber(c) for k, c in placed.items()}
    assert lamps["lit"][0]["game"] == "warm" and "game" not in lamps["off"][0]
    assert amber(import_bundle(off)) == lamps["off"]
    assert amber(import_bundle(lit)) == lamps["lit"]
    assert len([m for m in bpy.data.materials if m.get("greenware_role") == "amber"]) == 2
    Path(out).write_text(json.dumps({k: {"material": mat.name, "strength": strength}
                                    for k, (mat, strength) in lamps.items()}), encoding="utf8")
