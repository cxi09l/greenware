"""Run inside Blender (M1-52): import a bundle as the matrix does, move to one moment of its test clip, draw the
picture there, and write every skinned vertex at rest and at that moment.

    blender -b --factory-startup --python-exit-code 1 --python blender_mirror_pose.py -- <importer> <bundle> <seconds> <out>
"""
import json
import sys
from pathlib import Path

importer, bundle, seconds, out = sys.argv[sys.argv.index("--") + 1:]
sys.path[:0] = [importer]
import bpy  # noqa: E402

import receipt  # noqa: E402  the matrix's own Blender receipt: its import and its picture

out_dir = Path(out)
out_dir.mkdir(parents=True, exist_ok=True)
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
coll = receipt.import_bundle(bundle, [])
bpy.context.view_layer.update()
root = min((o for o in coll.objects if "greenware_level" in o), key=lambda o: o["greenware_level"])
(arm,) = [o for o in root.children if o.type == "ARMATURE"]
clip = arm["greenware_clip"]
scene = bpy.context.scene


def evaluated() -> list:
    ev = root.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = ev.to_mesh()
    pts = [list(ev.matrix_world @ v.co) for v in mesh.vertices]
    ev.to_mesh_clear()
    return pts


rest = [list(root.matrix_world @ v.co) for v in root.data.vertices]
f = clip["frame_start"] + float(seconds) * clip["fps"]
scene.frame_set(int(f), subframe=f - int(f))
posed = evaluated()
renderer = receipt._picture(receipt._meshes(receipt._tree(root)), out_dir / "posed.png")
(out_dir / "posed.json").write_text(json.dumps({"at": float(seconds), "renderer": renderer, "rest": rest,
                                                "posed": posed}), encoding="utf-8")
