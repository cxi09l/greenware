"""Project real imported box corners with Blender's own camera model."""
import json
import math
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

imports, side, cameras, dest = map(Path, sys.argv[sys.argv.index("--") + 1:])
sys.path.insert(0, str(imports / "greenware-blender"))
import greenware_blender

bpy.ops.wm.read_factory_settings(use_empty=True)
greenware_blender.register()
assert bpy.ops.import_scene.greenware(filepath=str(side)) == {"FINISHED"}
root, = [o for o in bpy.data.objects if o.get("greenware_level") == 0]
scene = bpy.context.scene
data = bpy.data.cameras.new("Greenware pose")
camera = bpy.data.objects.new("Greenware pose", data)
scene.collection.objects.link(camera)
scene.camera = camera
scene.render.engine = "BLENDER_WORKBENCH"
scene.render.film_transparent = True
scene.display.shading.light = "STUDIO"
scene.render.resolution_percentage = 100
positions = sorted({tuple(root.matrix_world @ v.co) for v in root.data.vertices})
observations = []
for i, view in enumerate(json.loads(cameras.read_bytes())["views"]):
    w, h = view["size"]
    scene.render.resolution_x, scene.render.resolution_y = w, h
    eye, target, up = [Vector(view[k]) for k in ("eye", "target", "up")]
    back = (eye - target).normalized()
    right = up.cross(back).normalized()
    camera.location = eye
    camera.rotation_euler = Matrix((right, back.cross(right), back)).transposed().to_euler()
    data.sensor_fit = "VERTICAL"
    if view.get("ortho_height"):
        data.type = "ORTHO"
        data.ortho_scale = view["ortho_height"]
    else:
        data.type = "PERSP"
        data.lens = data.sensor_height / (2 * math.tan(math.radians(view["fov_deg"]) / 2))
    bpy.context.view_layer.update()
    pixels = [world_to_camera_view(scene, camera, Vector(v)) for v in positions]
    observations.append({"vertices": positions, "pixels": [[p.x*w, (1-p.y)*h, p.z] for p in pixels]})
    scene.render.filepath = str(dest / f"blender-pose-{i}.png")
    bpy.ops.render.render(write_still=True)
(dest / "camera-projections.json").write_text(json.dumps(observations), encoding="utf-8")
