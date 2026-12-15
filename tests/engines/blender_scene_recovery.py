"""Inspect actual Blender datablocks after a scene is refused and after a valid retry."""
import hashlib
import json
from pathlib import Path
import sys

import bpy

package, scene = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, package)
from greenware_blender.transaction import import_bundle
from greenware_blender.update import update_placed_asset

scene = Path(scene)
asset = scene / "assets" / "cabinet"
cabinet = import_bundle(str(asset))
bpy.ops.object.select_all(action="DESELECT")
chosen = next(obj for obj in cabinet.objects if obj.type == "MESH")
chosen.select_set(True)
bpy.context.view_layer.objects.active = chosen


def snapshot():
    return {kind: sorted(v.as_pointer() for v in getattr(bpy.data, kind))
            for kind in ("objects", "meshes", "collections", "armatures", "materials", "images")}


before = snapshot()


def refuses(run, message):
    try:
        run()
    except ValueError as exc:
        assert message in str(exc), str(exc)
    else:
        raise AssertionError("A crossed revision was accepted")
    assert snapshot() == before
    assert bpy.context.active_object == chosen and chosen.select_get()


refuses(lambda: update_placed_asset(bpy.context, str(scene)), "assets folder")
side = asset / "cabinet.gw.json"
files = asset / "cabinet.files.json"
raw, inventory = side.read_bytes(), files.read_bytes()
changed = json.loads(raw)
changed["joints"] = []
side.write_bytes(json.dumps(changed).encode("utf-8"))
refuses(lambda: import_bundle(str(scene)), "inventory")
wrong = json.loads(inventory)
wrong["files"][side.name] = hashlib.sha256(side.read_bytes()).hexdigest()
files.write_bytes(json.dumps(wrong).encode("utf-8"))
refuses(lambda: import_bundle(str(scene)), "different sidecar")
side.write_bytes(raw)
files.write_bytes(inventory)
recovered = import_bundle(str(scene))
assert len(recovered.children) == 5 and "greenware_scene" in recovered
assert chosen in list(cabinet.objects)
