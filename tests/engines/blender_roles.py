"""Runs inside Blender for tests/engines/test_role_bindings.py (M1-12).

    blender -b --factory-startup --python-exit-code 1 --python blender_roles.py [--python <receipt.py>] -- <phase> ...

materials - <args.json>: the project makes its own material for each role, kept by a fake user; the importer's receipt
    script, run next, then reads a bundle back with them bound.
place     - <args.json> <out>: those materials, both assets imported, one slot of the placed kit given another
    material, the kit's bundle brought in again by Update placed asset, and the file saved as <out>.blend.
reopen    - <args.json> <out>: that file opened in a fresh process.
"""
import json
import os
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "importers" / "greenware-blender"))
import greenware_blender  # noqa: E402

args = json.loads(os.environ["GREENWARE_ROLES"])


def make_materials():
    for name, rgb in args["materials"].items():
        mat = bpy.data.materials.new(name)
        assert mat.name == name
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.8
        mat.use_fake_user = True


def drawn() -> dict:
    """What each placed asset's slots draw with, level by level; null for a material Greenware made."""
    out = {}
    for coll in bpy.data.collections:
        if "greenware_sidecar" not in coll:
            continue
        levels = {}
        for obj in coll.objects:
            if obj.type != "MESH":
                continue
            top = obj
            while "greenware_level" not in top:
                top = top.parent
            for slot, placed in zip(obj.data["greenware_roles"], obj.material_slots):
                mat = placed.material
                levels.setdefault(top["greenware_level"], {})[slot] = None if "greenware_role" in mat else mat.name
        out[coll.name] = [levels[k] for k in sorted(levels)]
    return out


def kit_base():
    obj, = [o for o in bpy.data.objects if o.get("greenware_level") == 0 and "post" in o.data.get("greenware_roles", [])]
    return obj


def sidecar(asset):
    path, = Path(args["bundles"][asset]).glob("*.gw.json")
    return str(path)


def place(steps):
    make_materials()
    for asset in ("kit", "cousin", "upper"):
        assert bpy.ops.import_scene.greenware(filepath=sidecar(asset)) == {"FINISHED"}
    steps["shared"] = drawn()
    base = kit_base()
    slot = base.material_slots[list(base.data["greenware_roles"]).index("post")]
    slot.link = "OBJECT"
    slot.material = bpy.data.materials["other"]
    bpy.ops.object.select_all(action="DESELECT")
    base.select_set(True)
    bpy.context.view_layer.objects.active = base
    assert bpy.ops.import_scene.greenware_update(filepath=sidecar("wider")) == {"FINISHED"}
    steps["width"] = round(base.dimensions.x, 4)
    steps["imported_again"] = drawn()
    assert bpy.ops.wm.save_as_mainfile(filepath=args["out"] + ".blend") == {"FINISHED"}


phase = args["phase"]
if phase == "materials":
    make_materials()
else:
    greenware_blender.register()
    steps = {}
    if phase == "place":
        place(steps)
    else:
        bpy.ops.wm.open_mainfile(filepath=args["out"] + ".blend")
        steps["reopened"] = drawn()
    Path(args["out"] + f".{phase}.json").write_text(json.dumps(steps), encoding="utf-8")
