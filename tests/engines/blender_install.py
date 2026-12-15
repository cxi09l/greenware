"""Runs inside Blender, from a folder outside the checkout, for the add-on install check (H3-PACKAGING).

    blender -b --python-exit-code 1 --python blender_install.py -- <out.json> <step>...

Steps: `install:<add-on zip>` (install and enable it, and save the preferences), `import:<sidecar>` (File > Import
through the registered operator), `save:<file.blend>`, `open:<file.blend>`. It reports whether the add-on is
enabled and where its modules came from, any error, and each imported mesh object: its polygons and its bounds.
"""
import json
import sys
import traceback
from pathlib import Path

import addon_utils
import bpy

args = sys.argv[sys.argv.index("--") + 1:]
out, steps = Path(args[0]), args[1:]
report = {"steps": [], "error": None}


def meshes() -> list:
    """The imported assets' meshes (a fresh profile's startup scene has its own cube)."""
    found = []
    imported = {o for c in bpy.data.collections if "greenware_sidecar" in c for o in c.all_objects}
    for obj in sorted(imported, key=lambda o: o.name):
        if obj.type != "MESH":
            continue
        pts = [obj.matrix_world @ v.co for v in obj.data.vertices]
        found.append({"name": obj.name, "polygons": len(obj.data.polygons),
                      "min": [round(min(p[i] for p in pts), 6) for i in range(3)],
                      "max": [round(max(p[i] for p in pts), 6) for i in range(3)]})
    return found


try:
    for step in steps:
        kind, _, arg = step.partition(":")
        if kind == "install":
            bpy.ops.preferences.addon_install(filepath=arg, overwrite=True)
            bpy.ops.preferences.addon_enable(module="greenware_blender")
            bpy.ops.wm.save_userpref()
        elif kind == "import":
            result = bpy.ops.import_scene.greenware(filepath=arg)
            assert result == {"FINISHED"}, result
        elif kind == "save":
            bpy.ops.wm.save_as_mainfile(filepath=arg)
        elif kind == "open":
            bpy.ops.wm.open_mainfile(filepath=arg)
        else:
            raise ValueError(f"unknown step {step}")
        report["steps"].append(step.split(":")[0])
except Exception:
    report["error"] = traceback.format_exc()

enabled, loaded = addon_utils.check("greenware_blender")
report["enabled"] = bool(enabled and loaded)
report["modules"] = {name: getattr(sys.modules[name], "__file__", None) for name in sorted(sys.modules)
                     if name.startswith("greenware")}
report["path"] = list(sys.path)
report["meshes"] = meshes()
out.write_text(json.dumps(report, indent=2), encoding="utf-8")
