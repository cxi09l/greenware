"""Runs inside a fresh Unreal editor, from outside the checkout, for the install check (H3-PACKAGING).

The project holds greenware_unreal under Content/Python, which Unreal puts on Python's path itself. Nothing of the
repository is on the path. It imports the bundle named in GREENWARE_INSTALL and reports where every greenware
module came from, the path, and the mesh: its triangles and its slots.
"""
import json
import os
from pathlib import Path
import sys
import traceback

import unreal

args = json.loads(os.environ["GREENWARE_INSTALL"])
report = {"error": None}
try:
    from greenware_unreal.importer import import_bundle

    mesh, _ = import_bundle(args["bundle"])
    report["mesh"] = mesh.get_path_name()
    report["triangles"] = mesh.get_num_triangles(0)
    report["slots"] = {str(m.material_slot_name): m.material_interface.get_name() for m in mesh.static_materials}
except Exception:
    report["error"] = traceback.format_exc()
report["modules"] = {name: getattr(sys.modules[name], "__file__", None) for name in sorted(sys.modules)
                     if name.startswith("greenware")}
report["path"] = list(sys.path)
Path(args["output"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
