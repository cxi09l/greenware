"""Runs inside Blender for MS-14: a build that missed its targets is refused, and nothing is added.

    blender -b --factory-startup --python-exit-code 1 --python blender_failed_bundle.py -- <root> <out.json> <failed> <good>

In order: import the failed folder as File > Import does (the transaction), then by the importer's own function;
import the good bundle; select its placement and update it from the failed folder, as the update command does.
Each refusal is reported with its message and what Blender's data held before and after it.
"""
import json
import sys
from pathlib import Path

args = sys.argv[sys.argv.index("--") + 1:]
root, out, failed, good = Path(args[0]), Path(args[1]), args[2], args[3]
sys.path[:0] = [str(root / "importers" / "greenware-blender"), str(root / "importers" / "shared")]

import bpy  # noqa: E402

from greenware_blender import importer  # noqa: E402
from greenware_blender.transaction import import_bundle  # noqa: E402 (as File > Import does)
from greenware_blender.update import update_placed_asset  # noqa: E402 (as the update command does)


def held() -> dict:
    """How many of each kind of data the file holds."""
    return {kind: len(getattr(bpy.data, kind)) for kind in
            ("collections", "objects", "meshes", "materials", "images", "armatures")}


def refused(name: str, call) -> dict:
    before = held()
    try:
        call()
    except Exception as e:  # the refusal is what is reported
        return {"step": name, "refused": True, "message": str(e), "before": before, "after": held()}
    return {"step": name, "refused": False, "before": before, "after": held()}


steps = [refused("import", lambda: import_bundle(failed)),
         refused("importer", lambda: importer.import_bundle(failed))]
bad = str(Path(good).parents[1] / "overfull")
overfull = [refused("import", lambda: import_bundle(bad))]
coll = import_bundle(good)
placed = {"collection": coll.name, "meshes": sorted(o.name for o in coll.all_objects if o.type == "MESH"),
          "sidecar": json.loads(coll["greenware_sidecar"])["fingerprint"]}
target = next(o for o in coll.all_objects if o.type == "MESH")
for other in bpy.context.selected_objects:  # the factory scene's cube starts selected
    other.select_set(False)
bpy.context.view_layer.objects.active = target
target.select_set(True)
steps.append(refused("update", lambda: update_placed_asset(bpy.context, Path(failed))))
overfull.append(refused("update", lambda: update_placed_asset(bpy.context, Path(bad))))
placed["sidecar_after_update"] = json.loads(coll["greenware_sidecar"])["fingerprint"]
out.write_text(json.dumps({"engine": bpy.app.version_string, "steps": steps, "placed": placed,
                           "overfull": overfull}, indent=2),
               encoding="utf-8")
