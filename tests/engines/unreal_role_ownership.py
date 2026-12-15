"""Runs inside a dedicated Unreal editor process for one phase of the role-ownership regression.

The project makes its own /Game/Greenware/Roles/MI_leaf (its own parent material and tint) before the first
import. A placed actor inherits the mesh's slot materials, with no component override. When the asset's
parts become ribbons, Greenware's own bark instance must turn two-sided and the project's leaf must stay.
"""
import json
import os
from pathlib import Path
import sys
import traceback

import unreal

importers = Path(__file__).resolve().parents[2] / "importers"
sys.path[:0] = [str(importers / "greenware-unreal"), str(importers / "shared")]
from greenware_unreal.importer import import_bundle, made_by_greenware

MAP = "/Game/RoleGate/Shrub"
LEAF = "/Game/Greenware/Roles/MI_leaf"
LABEL = "Placed shrub"
assets = unreal.EditorAssetLibrary
mel = unreal.MaterialEditingLibrary
levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def make_project_leaf():
    tools = unreal.AssetToolsHelpers.get_asset_tools()
    master = tools.create_asset("ProjectLeafMaster", "/Game/RoleGate", unreal.Material, unreal.MaterialFactoryNew())
    tint = mel.create_material_expression(master, unreal.MaterialExpressionVectorParameter)
    tint.set_editor_property("parameter_name", "ProjectTint")
    mel.connect_material_property(tint, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.recompile_material(master)
    assert assets.save_loaded_asset(master)
    mi = tools.create_asset("MI_leaf", "/Game/Greenware/Roles", unreal.MaterialInstanceConstant,
                            unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, master)
    assert mel.set_material_instance_vector_parameter_value(mi, "ProjectTint", unreal.LinearColor(0.1, 0.6, 0.2, 1.0))
    assert assets.save_loaded_asset(mi)
    return mi


def describe(mi):
    overrides = mi.get_editor_property("base_property_overrides")
    parent = mi.get_editor_property("parent")
    explicit = bool(overrides.get_editor_property("override_two_sided"))
    two_sided = overrides.get_editor_property("two_sided") if explicit else parent.get_editor_property("two_sided")
    tint = mel.get_material_instance_vector_parameter_value(mi, "ProjectTint")
    return {"object": mi.get_path_name(), "parent": parent.get_path_name(), "two_sided": bool(two_sided),
            "made_by_greenware": made_by_greenware(mi),
            "project_tint": [round(v, 3) for v in (tint.r, tint.g, tint.b, tint.a)]}


def scene(actor):
    comp = actor.static_mesh_component
    mesh = comp.static_mesh
    slots = {}
    for index, item in enumerate(mesh.static_materials):
        assert comp.get_material(index) == item.material_interface  # what the placed actor draws with
        slots[str(item.material_slot_name)] = describe(item.material_interface)
    return {"actor_guid": actor.get_editor_property("actor_guid").to_string(), "mesh": mesh.get_path_name(),
            "actor_overrides": len(comp.get_editor_property("override_materials")), "slots": slots,
            "triangles": mesh.get_num_triangles(0), "project_leaf": describe(assets.load_asset(LEAF))}


def run(args):
    phase = args["phase"]
    out = {"engine": unreal.SystemLibrary.get_engine_version(), "pid": os.getpid(), "phase": phase}
    if phase == "place":
        assert levels.new_level(MAP)
        make_project_leaf()
        mesh, _ = import_bundle(args["bundles"]["solid"])
        actor = actors.spawn_actor_from_object(mesh, unreal.Vector(17, -23, 41))
        actor.set_actor_label(LABEL)
        assert levels.save_current_level()
    else:
        assert levels.load_level(MAP)
        (actor,) = [a for a in actors.get_all_level_actors() if a.get_actor_label() == LABEL]
        if phase == "sheets":
            out["before"] = scene(actor)
            previous = actor.static_mesh_component.static_mesh
            revised, _ = import_bundle(args["bundles"]["sheets"])
            assert previous == revised == actor.static_mesh_component.static_mesh
            assert levels.save_current_level()
        else:
            assert phase == "reopen"
    out["scene"] = scene(actor)
    return out


args = json.loads(os.environ["GREENWARE_ROLE_GATE"])
try:
    receipt = run(args)
except Exception:
    receipt = {"error": traceback.format_exc()}
Path(args["output"]).write_text(json.dumps(receipt, indent=2), encoding="utf-8")
