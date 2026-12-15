"""Check both public ways in before any previous placement exists."""
import json
from pathlib import Path
import sys

import bpy

root, folder, output, *bad = sys.argv[sys.argv.index("--") + 1:]
base = Path(root) / "importers"
sys.path[:0] = [str(base / "greenware-blender"), str(base / "shared")]

from greenware_blender import importer, transaction


def snapshot():
    return tuple(tuple(each.as_pointer() for each in getattr(bpy.data, name)) for name in
                 ("collections", "objects", "meshes", "materials", "images", "armatures"))


cases = Path(folder)
results = {}
for case in bad:
    result = {"rejected": True, "unplaced": True}
    for call in (importer.import_bundle, transaction.import_bundle):
        before = snapshot()
        loaded = []
        try:
            if call is transaction.import_bundle:
                call(str(cases / case), loaded)
            else:
                call(str(cases / case))
        except (ValueError, FileNotFoundError) as exc:
            result["reason"] = str(exc)
        else:
            result["rejected"] = False
        if before != snapshot() or loaded:
            result["unplaced"] = False
    results[case] = result
for key in ("good", "runtime"):
    loaded = []
    placed = transaction.import_bundle(str(cases / key), loaded)
    assert any(o.type == "MESH" for o in placed.all_objects)
    results[key] = loaded
assert importer.import_bundle(str(cases / "runtime")).all_objects
Path(output).write_text(json.dumps(results), encoding="utf-8")
