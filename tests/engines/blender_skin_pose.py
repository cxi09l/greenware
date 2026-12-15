"""Run inside Blender (M2-01): import a bundle as the matrix does; write every skinned vertex at rest with its
influences as Blender holds them (vertex groups), and at each moment asked for its posed place; draw the picture at
rest and at each moment.

    blender -b --factory-startup --python-exit-code 1 --python blender_skin_pose.py -- <importer> <bundle> <out> <s>...
"""
import json
import sys
from pathlib import Path

args = sys.argv[sys.argv.index("--") + 1:]
importer, bundle, out, moments = args[0], args[1], args[2], [float(s) for s in args[3:]]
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
names = [g.name for g in root.vertex_groups]


def evaluated() -> list:
    ev = root.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = ev.to_mesh()
    pts = [list(ev.matrix_world @ v.co) for v in mesh.vertices]
    ev.to_mesh_clear()
    return pts


rest = [list(root.matrix_world @ v.co) for v in root.data.vertices]
influences = [{names[g.group]: g.weight for g in v.groups if g.weight > 0} for v in root.data.vertices]
scene.frame_set(int(clip["frame_start"]))
meshes = receipt._meshes(receipt._tree(root))
renderer = receipt._picture(meshes, out_dir / "rest.png")
posed = []
for s in moments:
    f = clip["frame_start"] + s * clip["fps"]
    scene.frame_set(int(f), subframe=f - int(f))
    posed.append({"at": s, "position": evaluated()})
    receipt._picture(receipt._meshes(receipt._tree(root)), out_dir / f"bent-{s:g}.png")
(out_dir / "skin.json").write_text(json.dumps({"renderer": renderer, "rest": rest, "influences": influences,
                                               "posed": posed}), encoding="utf-8")
