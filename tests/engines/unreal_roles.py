"""Runs inside a fresh Unreal editor process for tests/engines/test_role_bindings.py (M1-12).

place  - the project makes its own instance for each role, imports the assets, places the kit and its cousin in a map,
         gives one slot of each placed copy another material, imports a revised kit and the cousin again, and saves.
reopen - that map in a fresh process.
delete - that map again; the project's MI_metal deleted, and both assets imported again.
"""
import json
import os
from pathlib import Path
import sys
import traceback

import unreal

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "importers" / "greenware-unreal"))
from greenware_unreal.importer import import_bundle, made_by_greenware  # noqa: E402

MAP, MINE = "/Game/RoleBindings/Placed", "/Game/RoleBindings"
assets = unreal.EditorAssetLibrary
mel = unreal.MaterialEditingLibrary
levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def make_materials(colours):
    tools = unreal.AssetToolsHelpers.get_asset_tools()
    master = tools.create_asset("M_Project", MINE, unreal.Material, unreal.MaterialFactoryNew())
    tint = mel.create_material_expression(master, unreal.MaterialExpressionVectorParameter)
    tint.set_editor_property("parameter_name", "ProjectTint")
    mel.connect_material_property(tint, "", unreal.MaterialProperty.MP_BASE_COLOR)
    master.set_editor_property("two_sided", True)
    master.set_editor_property("used_with_skeletal_mesh", True)
    mel.recompile_material(master)
    assert assets.save_loaded_asset(master)
    for name, rgb in colours.items():
        folder = MINE if name.startswith("other") else "/Game/Greenware/Roles"
        mi = tools.create_asset(f"MI_{name}", folder, unreal.MaterialInstanceConstant,
                                unreal.MaterialInstanceConstantFactoryNew())
        assert mi.get_name() == f"MI_{name}", (name, mi.get_name())
        mel.set_material_instance_parent(mi, master)
        assert mel.set_material_instance_vector_parameter_value(mi, "ProjectTint", unreal.LinearColor(*rgb, 1.0))
        assert assets.save_loaded_asset(mi)


def drawn() -> dict:
    """What each placed actor's slots draw with; null for an instance Greenware made."""
    out = {}
    for actor in actors.get_all_level_actors():
        if actor.get_actor_label() not in ("kit", "cousin"):
            continue
        slots = out.setdefault(actor.get_actor_label(), {})
        for comp in actor.get_components_by_class(unreal.StaticMeshComponent):
            for i, m in enumerate(comp.static_mesh.static_materials):
                mi = comp.get_material(i)
                slots[str(m.material_slot_name)] = (
                    "nothing" if mi is None else None if made_by_greenware(mi) else mi.get_name()[len("MI_"):])
    return out


def component(label, name):
    actor, = [a for a in actors.get_all_level_actors() if a.get_actor_label() == label]
    comp, = [c for c in actor.get_components_by_class(unreal.StaticMeshComponent)
             if name in [str(m.material_slot_name) for m in c.static_mesh.static_materials]]
    return comp, [str(m.material_slot_name) for m in comp.static_mesh.static_materials].index(name)


def run(args) -> dict:
    out = {"pid": os.getpid()}
    if args["phase"] == "place":
        assert levels.new_level(MAP)
        make_materials(args["materials"])
        for asset, x in (("kit", 0), ("cousin", 200)):
            made, _ = import_bundle(args["bundles"][asset])
            actors.spawn_actor_from_object(made, unreal.Vector(x, 0, 0)).set_actor_label(asset)
        out["shared"] = drawn()
        other = assets.load_asset(f"{MINE}/MI_other")
        for label, name in (("kit", "post"), ("cousin", "bush")):  # the project's own choice on each placed copy
            comp, i = component(label, name)
            comp.set_material(i, other)
        assert levels.save_current_level()
        import_bundle(args["bundles"]["wider"])
        import_bundle(args["bundles"]["cousin"])
        out["imported_again"] = drawn()
        box = component("kit", "base")[0].static_mesh.get_bounding_box()
        out["width"] = round(box.max.x - box.min.x, 3)
        assert levels.save_current_level()
    else:
        assert levels.load_level(MAP)
        out["reopened"] = drawn()
    if args["phase"] == "delete":
        assert assets.delete_asset("/Game/Greenware/Roles/MI_metal")
        out["emptied"] = drawn()
        import_bundle(args["bundles"]["wider"])
        import_bundle(args["bundles"]["cousin"])
        out["deleted"] = drawn()
    return out


args = json.loads(os.environ["GREENWARE_ROLES"])
try:
    report = run(args)
except Exception:
    report = {"error": traceback.format_exc()}
Path(args["out"] + f".{args['phase']}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
