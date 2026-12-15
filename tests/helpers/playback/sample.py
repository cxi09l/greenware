"""Sample world-space vertices after Blender evaluates the imported Actions and modifiers."""
import json
from pathlib import Path
import sys

import bpy

folder, addon = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, addon)
from greenware_blender import importer
from greenware_blender.performance import play


def points(collection):
    graph = bpy.context.evaluated_depsgraph_get()
    return [list(m.matrix_world @ v.co) for obj in collection.all_objects
            if obj.type == "MESH" and obj.find_armature()
            for m in (obj.evaluated_get(graph),) for v in m.data.vertices]


report = {}
scene = bpy.context.scene
scene.render.fps = 24
scene.render.fps_base = 1
for bits in ("8", "16"):
    coll = importer.import_bundle(str(Path(folder) / bits))
    arm, = [obj for obj in coll.all_objects if obj.type == "ARMATURE"]
    play(arm, "bend")
    scene.frame_set(scene.frame_start)
    result = {"rest": points(coll)}
    for clip in ("bend", "lift"):
        play(arm, clip)
        result[clip] = []
        for frame in (6, 12):
            scene.frame_set(scene.frame_start + frame)
            result[clip].append(points(coll))
        scene.frame_set(scene.frame_start)
    report[bits] = result
(Path(folder) / "blender.json").write_text(json.dumps(report))
