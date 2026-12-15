"""Runs inside a fresh Unreal editor process for one phase of the role-name regression (BLENDER-ROLES).

Steps, from GREENWARE_ROLE_NAMES as JSON: `project:<name>:<one|two>` (the project makes its own untagged
/Game/Greenware/Roles/<name>, with its own parent material), `import:<bundle dir>`, `try-import:<bundle dir>`
(an import that may be refused: its message is reported), `read:<mesh path>` (a mesh imported in an earlier
process) and `reread` (every mesh this process imported, read again). It reports each mesh's slots (the material
bound, whether it draws both faces, whether Greenware made it and for which role and sidedness), every refusal,
every asset under /Game/Greenware/Roles, and every asset Greenware imported.
"""
import json
import os
from pathlib import Path
import sys
import traceback

import unreal

importers = Path(__file__).resolve().parents[2] / "importers"
sys.path[:0] = [str(importers / "greenware-unreal"), str(importers / "shared")]
from greenware_unreal.importer import import_bundle, made_by_greenware  # noqa: E402

ROLES = "/Game/Greenware/Roles"
assets = unreal.EditorAssetLibrary
mel = unreal.MaterialEditingLibrary


def make_project_instance(name: str, two_sided: bool):
    tools = unreal.AssetToolsHelpers.get_asset_tools()
    master = tools.create_asset(f"{name}Master", "/Game/RoleNames", unreal.Material, unreal.MaterialFactoryNew())
    master.set_editor_property("two_sided", two_sided)
    mel.recompile_material(master)
    assert assets.save_loaded_asset(master)
    mi = tools.create_asset(name, ROLES, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    assert mi.get_name() == name, (name, mi.get_name())
    mel.set_material_instance_parent(mi, master)
    assert assets.save_loaded_asset(mi)


def describe(mi) -> dict:
    overrides = mi.get_editor_property("base_property_overrides")
    parent = mi.get_editor_property("parent")
    explicit = bool(overrides.get_editor_property("override_two_sided"))
    two_sided = overrides.get_editor_property("two_sided") if explicit else parent.get_editor_property("two_sided")
    return {"name": mi.get_name(), "object": mi.get_path_name(), "two_sided": bool(two_sided),
            "made_by_greenware": made_by_greenware(mi),
            "role": assets.get_metadata_tag(mi, "GreenwareRole") or None,
            "made_for_two_sided": assets.get_metadata_tag(mi, "GreenwareTwoSided") or None}


def mesh_slots(mesh) -> dict:
    return {"mesh": mesh.get_path_name(),
            "slots": {str(m.material_slot_name): describe(m.material_interface) for m in mesh.static_materials}}


def run(steps: list) -> dict:
    out = {"engine": unreal.SystemLibrary.get_engine_version(), "pid": os.getpid(), "meshes": [], "refused": []}
    imported = []
    for step in steps:
        kind, _, arg = step.partition(":")
        if kind == "project":
            name, sides = arg.rsplit(":", 1)
            make_project_instance(name, sides == "two")
        elif kind in ("import", "try-import"):
            try:
                mesh, _ = import_bundle(arg)
            except Exception as e:
                if kind == "import":
                    raise
                out["refused"].append({"bundle": Path(arg).name, "message": str(e)})
                continue
            out["meshes"].append(mesh_slots(mesh))
            imported.append(mesh.get_path_name())
        elif kind == "reread":
            out["meshes"] += [mesh_slots(assets.load_asset(path)) for path in imported]
        elif kind == "read":
            out["meshes"].append(mesh_slots(assets.load_asset(arg)))
        else:
            raise ValueError(f"unknown step {step}")
    made = "/Game/Greenware/Assets"
    out["assets"] = sorted(assets.list_assets(made, recursive=True)) if assets.does_directory_exist(made) else []
    found = [assets.load_asset(p) for p in assets.list_assets(ROLES, recursive=False)]         if assets.does_directory_exist(ROLES) else []
    out["roles"] = {mi.get_name(): describe(mi) for mi in found if isinstance(mi, unreal.MaterialInstanceConstant)}
    return out


args = json.loads(os.environ["GREENWARE_ROLE_NAMES"])
try:
    receipt = run(args["steps"])
except Exception:
    receipt = {"error": traceback.format_exc()}
Path(args["output"]).write_text(json.dumps(receipt, indent=2), encoding="utf-8")
