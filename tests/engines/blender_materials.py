"""Runs inside Blender for the role materials check.

    blender -b --factory-startup --python-exit-code 1 --python blender_materials.py -- <root> <out.json> <step>...

Steps, in order: `open:<file.blend>`, `project-leaf` (the project makes its own `leaf`, red, kept by a fake user),
`project:<name>:<one|two>` (the project makes its own untagged material of that name and sidedness, blue, kept by
a fake user), `tagged:<name>:<role>:<one|two>` (a material tagged as Greenware's for that role and sidedness, as an
older importer left it), `import:<bundle dir>`, `try-import:<bundle dir>` (an import that may be refused: its
message is reported), `save:<file.blend>`. Then it reports every imported asset: for each role its polygons draw,
the material bound there and whether it draws both faces; every refusal; and every material in the file.
"""
import json
import sys
from pathlib import Path

args = sys.argv[sys.argv.index("--") + 1:]
root, out, steps = Path(args[0]), Path(args[1]), args[2:]
sys.path[:0] = [str(root / "importers" / "greenware-blender"), str(root / "importers" / "shared")]

import bpy  # noqa: E402

from greenware_blender.transaction import import_bundle  # noqa: E402 (as File > Import does)


def _roles(mesh) -> list:
    """Each slot's role: what the importer recorded, or (before it did) the material's own name."""
    if "greenware_roles" in mesh:
        return [str(r) for r in mesh["greenware_roles"]]
    return [m.name if m else "" for m in mesh.materials]


def _asset(coll) -> dict:
    roles: dict = {}
    for obj in coll.all_objects:
        if obj.type != "MESH":
            continue
        mesh, slots = obj.data, _roles(obj.data)
        for index in sorted({p.material_index for p in mesh.polygons}):
            mat = mesh.materials[index]
            seen = {"material": mat.name, "draws_both_faces": not mat.use_backface_culling}
            if seen not in roles.setdefault(slots[index], []):
                roles[slots[index]].append(seen)
    return {"collection": coll.name, "roles": roles}


def _kept(name: str, two_sided: bool, color):
    mat = bpy.data.materials.new(name)
    assert mat.name == name, (name, mat.name)
    mat.diffuse_color = color
    mat.use_backface_culling = not two_sided
    mat.use_fake_user = True
    return mat


imported, refused = [], []
for step in steps:
    kind, _, arg = step.partition(":")
    if kind == "open":
        bpy.ops.wm.open_mainfile(filepath=arg)
        marked = [c for c in bpy.data.collections if "greenware_test_import" in c]
        imported = [c.name for c in sorted(marked, key=lambda c: c["greenware_test_import"])]
    elif kind == "project-leaf":
        mat = bpy.data.materials.new("leaf")
        mat.diffuse_color = (0.9, 0.1, 0.1, 1.0)
        mat.use_backface_culling = True
        mat.use_fake_user = True
    elif kind == "project":
        name, sides = arg.split(":")
        _kept(name, sides == "two", (0.1, 0.2, 0.9, 1.0))
    elif kind == "tagged":
        name, role, sides = arg.split(":")
        mat = _kept(name, sides == "two", (0.5, 0.5, 0.5, 1.0))
        mat["greenware_role"], mat["greenware_two_sided"] = role, sides == "two"
    elif kind in ("import", "try-import"):
        before = {c.name for c in bpy.data.collections}
        try:
            coll = import_bundle(arg)
        except Exception as e:
            if kind == "import":
                raise
            refused.append({"bundle": Path(arg).name, "message": str(e),
                            "new_collections": sorted({c.name for c in bpy.data.collections} - before)})
            continue
        coll["greenware_test_import"] = len(imported)
        imported.append(coll.name)
    elif kind == "save":
        bpy.ops.wm.save_as_mainfile(filepath=arg)
    else:
        raise SystemExit(f"unknown step {step}")

report = {
    "assets": [_asset(bpy.data.collections[name]) for name in imported],
    "refused": refused,
    "materials": {m.name: {"role": m.get("greenware_role"), "made_for": m.get("greenware_two_sided"),
                           "draws_both_faces": not m.use_backface_culling,
                           "color": [round(c, 4) for c in m.diffuse_color], "fake_user": m.use_fake_user}
                  for m in bpy.data.materials},
}
out.write_text(json.dumps(report, indent=2), encoding="utf-8")
