"""M1-51 in Blender: place the skier, show jacket_a and hide jacket_b, pose the common armature, save, reopen.

    blender -b --factory-startup --python-exit-code 1 --python blender_swap_slots.py -- <phase> <bundle> <work>

`place` imports the bundle through greenware-blender, moves the placed asset, hides jacket_b, plays the test clip to
its combined pose, records each skinned object and draws the picture, then saves the .blend. `reopen` opens that
file in a new process and records the same things again."""
import json
import os
from pathlib import Path
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "importers" / "greenware-blender"))

import greenware_blender  # noqa: E402
from greenware_blender.transaction import import_bundle  # noqa: E402

PLACE = (0.75, -0.25, 0.0)  # where the placed copy stands


def skinned(root):
    own = [root] if root.type == "MESH" else []
    return own + sorted((o for o in root.children if "greenware_slot" in o), key=lambda o: o["greenware_slot"])


def record(root, at):
    arm = next(o for o in root.children if o.type == "ARMATURE")
    clip = arm["greenware_clip"]
    frame = clip["frame_start"] + at * clip["fps"]
    bpy.context.scene.frame_set(int(frame), subframe=frame - int(frame))
    bpy.context.view_layer.update()
    place = root.matrix_world.inverted()
    out = []
    # Blender leaves a hidden object out of evaluation, so a hidden slot is shown while it is read.
    shown = {o.name: o.visible_get() for o in skinned(root)}
    hidden = [o for o in skinned(root) if o.hide_viewport]
    for o in hidden:
        o.hide_viewport = False
    bpy.context.view_layer.update()
    for o in skinned(root):
        ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = ev.to_mesh()
        posed = [list(place @ (ev.matrix_world @ v.co)) for v in mesh.vertices]
        ev.to_mesh_clear()
        mods = [m for m in o.modifiers if m.type == "ARMATURE"]
        out.append({"object": o.name, "slot": o.get("greenware_slot"), "mesh": o.data.name,
                    "visible": shown[o.name], "hide_render": o.hide_render,
                    "skeleton": [m.object.name for m in mods], "joints": [g.name for g in o.vertex_groups],
                    "rest": [list(v.co) for v in o.data.vertices], "posed": posed})
    for o in hidden:
        o.hide_viewport = True
    bpy.context.view_layer.update()
    return {"armature": arm.name, "bones": [b.name for b in arm.data.bones], "at": at,
            "placed": [round(x, 6) for x in root.matrix_world.translation], "objects": out}


def picture(root, path):
    scene = bpy.context.scene
    objs = [o for o in skinned(root) if o.visible_get()]
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    centre, span = (lo + hi) / 2, (hi - lo).length
    data = bpy.data.cameras.new("swap_camera")
    cam = bpy.data.objects.new("swap_camera", data)
    scene.collection.objects.link(cam)
    cam.location = centre + Vector((-0.55, -1.0, 0.45)).normalized() * span * 1.9
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.render.resolution_x = scene.render.resolution_y = 512
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def run():
    phase, bundle, work = sys.argv[sys.argv.index("--") + 1:][:3]
    work = Path(work)
    saved = work / "skier.blend"
    side = json.loads(next(Path(bundle).glob("*.gw.json")).read_text(encoding="utf-8"))
    at = float(side["skeleton"]["clip"]["samples_s"][-1])  # the combined pose: every bone turned
    if phase == "place":
        bpy.ops.wm.read_factory_settings(use_empty=True)
        greenware_blender.register()
        coll = import_bundle(bundle)
        coll["swap_slot_test"] = True
        (root,) = [o for o in coll.objects if "greenware_level" in o]
        root.location = PLACE
        by_slot = {o["greenware_slot"]: o for o in root.children if "greenware_slot" in o}
        by_slot["jacket_b"].hide_viewport = by_slot["jacket_b"].hide_render = True
        by_slot["jacket_a"].hide_viewport = by_slot["jacket_a"].hide_render = False
    else:
        bpy.ops.wm.open_mainfile(filepath=str(saved))
        (coll,) = [c for c in bpy.data.collections if c.get("swap_slot_test")]
        (root,) = [o for o in coll.objects if "greenware_level" in o]
    result = {"pid": os.getpid(), "engine": bpy.app.version_string, "phase": phase, **record(root, at)}
    picture(root, work / f"{phase}.png")
    if phase == "place":
        bpy.context.scene.frame_set(bpy.context.scene.frame_start)
        assert bpy.ops.wm.save_as_mainfile(filepath=str(saved)) == {"FINISHED"}
    (work / f"{phase}.json").write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    run()
