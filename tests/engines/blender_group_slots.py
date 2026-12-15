"""Save and reopen a placed bridge, with one object-level rail material."""
from collections import Counter
import json
import os
from pathlib import Path
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "importers" / "greenware-blender"))

import greenware_blender
from greenware_blender.transaction import import_bundle


def camera_for(objects):
    points = [obj.matrix_world @ Vector(corner) for obj in objects for corner in obj.bound_box]
    low, high = [Vector([f(p[i] for p in points) for i in range(3)]) for f in (min, max)]
    center = (high + low) / 2
    span = (high - low).length
    bpy.ops.object.camera_add(location=center + Vector((1.2, -2, 1.35)).normalized() * span * 2)
    camera = bpy.context.object
    camera.rotation_euler = (center - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = span * 1.18
    scene = bpy.context.scene
    scene.camera = camera
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.display.shading.show_cavity = True
    scene.render.resolution_x = scene.render.resolution_y = 512
    scene.render.resolution_percentage = 100


def matrix(m):
    return [[round(float(v), 6) for v in row] for row in m]


def inspect(objects):
    data = []
    for obj in sorted(objects, key=lambda o: o["greenware_level"]):
        slots = list(obj.data["greenware_roles"])
        counts = Counter(slots[p.material_index] for p in obj.data.polygons)
        data.append({
            "level": obj["greenware_level"], "object": obj.name, "mesh": obj.data.name,
            "triangles_by_slot": dict(counts), "world": matrix(obj.matrix_world),
            "bindings": {name: {"link": slot.link, "effective": slot.material.name,
                                "asset": obj.data.materials[i].name,
                                "role": obj.data.materials[i].get("greenware_role")}
                         for i, (name, slot) in enumerate(zip(slots, obj.material_slots))},
        })
    return data


def run():
    phase, bundle, work, *companion = sys.argv[sys.argv.index("--") + 1:]
    work = Path(work)
    project = work / "bridge.blend"
    if phase == "place":
        bpy.ops.wm.read_factory_settings(use_empty=True)
        greenware_blender.register()
        coll = import_bundle(bundle)
        coll["rails_rebound_test"] = True
    else:
        assert phase == "reopen"
        bpy.ops.wm.open_mainfile(filepath=str(project))
        coll, = [c for c in bpy.data.collections if c.get("rails_rebound_test")]
    objects = [o for o in coll.objects if "greenware_level" in o]
    bpy.context.view_layer.update()

    result = {"pid": os.getpid(), "engine": bpy.app.version_string}
    if phase == "place":
        result["original"] = inspect(objects)
        if companion:
            other = import_bundle(companion[0])
            other["rails_companion_test"] = True
            other.hide_render = True
            other.hide_viewport = True
            result["original_after_companion"] = inspect(objects)
        camera_for([o for o in objects if o["greenware_level"] == 0])
        paint = bpy.data.materials.new("Project rail blue")
        paint.diffuse_color = (0.025, 0.42, 0.83, 1)
        result["operator_selections"] = []
        for obj in sorted(objects, key=lambda o: o["greenware_level"], reverse=True):
            hidden = obj.hide_viewport
            obj.hide_viewport = False
            bpy.context.view_layer.update()
            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            before_select = inspect([obj])
            assert bpy.ops.object.greenware_select_group_slot(group="rails") == {"FINISHED"}
            assert inspect([obj]) == before_select
            alias = obj.data["greenware_roles"][obj.active_material_index]
            assert alias == "rails"
            result["operator_selections"].append({"level": obj["greenware_level"], "group": alias})
            slot = obj.material_slots[obj.active_material_index]
            slot.link = "OBJECT"
            slot.material = paint
            obj.hide_viewport = hidden
        bpy.context.view_layer.update()
        assert bpy.ops.wm.save_as_mainfile(filepath=str(project)) == {"FINISHED"}
    result["placed"] = inspect(objects)
    for candidate in bpy.data.collections:
        if candidate.get("rails_companion_test"):
            other, = [o for o in candidate.objects if "greenware_level" in o]
            mat, = other.data.materials
            result["companion_deck"] = {"asset": mat.name, "role": mat.get("greenware_role")}
    result["camera"] = matrix(bpy.context.scene.camera.matrix_world)
    if phase == "reopen":
        bpy.context.scene.render.filepath = str(work / "rebound.png")
        bpy.ops.render.render(write_still=True)
    (work / f"{phase}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    run()
