"""Fresh-process driver for applied-scale and original-bundle verification."""
import json
from pathlib import Path
import sys

import bpy

imports, phase, blend, a, c, report = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, imports)
import greenware_blender
from greenware_blender.mesh_data import BASELINE, Geometry

greenware_blender.register()
if phase in ("edit", "legacy"):
    bpy.ops.import_scene.greenware(filepath=a)
else:
    bpy.ops.wm.open_mainfile(filepath=blend)
coll, = [coll for coll in bpy.data.collections if "greenware_sidecar" in coll]
root = next(obj for obj in coll.objects if obj.get("greenware_level") == 0)
bpy.ops.object.select_all(action="DESELECT")
root.select_set(True)
bpy.context.view_layer.objects.active = root


def read_scene():
    return {
        "meshes": {obj.name: [Geometry.read(obj.data).digest(), obj.get(BASELINE)]
                   for obj in coll.objects if obj.type == "MESH"},
        "widths": [round(max(v.co[i] for v in root.data.vertices) - min(v.co[i] for v in root.data.vertices), 6)
                   for i in range(3)],
        "root_scale": list(root.scale),
        "sidecar": coll["greenware_sidecar"],
        "inventory": {name: sorted(d.name for d in getattr(bpy.data, name))
                      for name in ("objects", "meshes", "collections", "materials")},
    }


result = {}
if phase == "edit":
    root.scale = (2, 2, 2)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
elif phase == "legacy":
    for obj in coll.objects:
        if BASELINE in obj:
            del obj[BASELINE]
elif phase != "reopen":
    kwargs = {"filepath": c}
    if phase in ("wrong-original", "verified"):
        kwargs["original_filepath"] = c if phase == "wrong-original" else a
    try:
        result["status"] = sorted(bpy.ops.import_scene.greenware_update(**kwargs))
    except RuntimeError as exc:
        result["error"] = str(exc)
result["scene"] = read_scene()
if phase != "reopen":
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=blend)
Path(report).write_text(json.dumps(result, indent=2), encoding="utf-8")
