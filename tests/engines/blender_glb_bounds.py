"""Runs inside Blender for GLB-BOUNDS: one import through the registered File > Import operator.

    blender -b --factory-startup --python-exit-code 1 --python blender_glb_bounds.py -- <repo> <out.json> <bundle dir>

It registers the add-on from the checkout, imports the bundle's sidecar through `import_scene.greenware`, and reports
the operator's result or error, and every collection, object, mesh, material and image that was not there before.
"""
import json
import sys
from pathlib import Path

import bpy

args = sys.argv[sys.argv.index("--") + 1:]
root, out, bundle = Path(args[0]), Path(args[1]), Path(args[2])
sys.path.insert(0, str(root / "importers" / "greenware-blender"))
import greenware_blender  # noqa: E402

greenware_blender.register()
KINDS = ("collections", "objects", "meshes", "materials", "images")


def names() -> dict:
    return {kind: {d.name for d in getattr(bpy.data, kind)} for kind in KINDS}


before = names()
report = {"result": None, "error": None}
try:
    (sidecar,) = bundle.glob("*.gw.json")
    report["result"] = sorted(bpy.ops.import_scene.greenware(filepath=str(sidecar)))
except Exception as e:  # the operator's exception reaches the caller as a RuntimeError, traceback and all
    lines = [line for line in str(e).strip().splitlines() if line and not line.startswith("Location:")]
    report["error"] = lines[-1] if lines else str(e)  # the exception's own line, without the traceback's paths
after = names()
report["made"] = {kind: sorted(after[kind] - before[kind]) for kind in KINDS}
report["polygons"] = {o.name: len(o.data.polygons) for o in bpy.data.objects if o.type == "MESH"}
out.write_text(json.dumps(report, indent=2), encoding="utf-8")
