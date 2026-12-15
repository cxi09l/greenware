"""Save and reopen a placed Unreal bridge with a rails-only component override."""
from collections import Counter
import json
import os
from pathlib import Path
import sys
import traceback

import unreal

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "importers" / "greenware-unreal"))
from greenware_unreal.image import write_png
from greenware_unreal.importer import import_bundle

MAP = "/Game/GroupSlots/Bridge"
LABEL = "Placed footbridge"
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)


def rail_blue():
    asset = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
        "ProjectRailBlue", "/Game/GroupSlots", unreal.Material, unreal.MaterialFactoryNew())
    mel = unreal.MaterialEditingLibrary
    node = mel.create_material_expression(asset, unreal.MaterialExpressionConstant3Vector)
    node.set_editor_property("constant", unreal.LinearColor(0.025, 0.42, 0.83, 1))
    mel.connect_material_property(node, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.recompile_material(asset)
    assert unreal.EditorAssetLibrary.save_loaded_asset(asset)
    return asset


def names(mesh):
    return [str(m.material_slot_name) for m in mesh.static_materials]


def inspect(actor):
    comp = actor.static_mesh_component
    mesh = comp.static_mesh
    slots = names(mesh)
    layers = []
    for level in range(mesh.get_num_lods()):
        dm = unreal.DynamicMesh()
        lod = unreal.GeometryScriptMeshReadLOD()
        lod.lod_type = unreal.GeometryScriptLODType.RENDER_DATA
        lod.lod_index = level
        unreal.GeometryScript_AssetUtils.copy_mesh_from_static_mesh_v2(
            mesh, dm, unreal.GeometryScriptCopyMeshFromAssetOptions(), lod)
        ids = range(unreal.GeometryScript_MeshQueries.get_num_triangle_i_ds(dm))
        materials = unreal.GeometryScript_Materials
        counts = Counter(slots[next(i for i in materials.get_triangle_material_id(dm, t) if type(i) is int)]
                         for t in ids)
        layers.append({"level": level, "triangles_by_slot": dict(counts)})
    return {
        "actor": actor.get_path_name(), "guid": actor.get_editor_property("actor_guid").to_string(),
        "mesh": mesh.get_path_name(), "mesh_components": len(actor.get_components_by_class(unreal.StaticMeshComponent)),
        "location_cm": [actor.get_actor_location().x, actor.get_actor_location().y, actor.get_actor_location().z],
        "levels": layers,
        "bindings": {name: {"effective": comp.get_material(i).get_path_name(), **asset_role(mesh, name)}
                     for i, name in enumerate(slots)},
    }


def asset_role(mesh, slot):
    material = mesh.static_materials[names(mesh).index(slot)].material_interface
    role = unreal.EditorAssetLibrary.get_metadata_tag(material, "GreenwareRole")
    return {"asset": material.get_path_name(), "role": role}


def picture(path, actor):
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    center, extent = actor.get_actor_bounds(False)
    direction = unreal.Vector(1.2, 2, 1.35)
    eye = center + (direction / direction.length()) * (4 * extent.length())
    rot = unreal.MathLibrary.find_look_at_rotation(eye, center)
    cap = actors.spawn_actor_from_class(unreal.SceneCapture2D, eye, rot, transient=True)
    sun = actors.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 500),
                                       unreal.Rotator(pitch=-55, yaw=-100), transient=True)
    try:
        actor.static_mesh_component.set_forced_lod_model(1)
        sun.light_component.set_intensity(4)
        component = cap.capture_component2d
        component.fov_angle = 36
        component.capture_source = unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR
        component.capture_every_frame = False
        size = 512
        target = unreal.RenderingLibrary.create_render_target2d(
            world, size, size, unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
        component.texture_target = target
        pp = component.post_process_settings
        pp.override_auto_exposure_method = True
        pp.auto_exposure_method = unreal.AutoExposureMethod.AEM_MANUAL
        pp.override_auto_exposure_bias = True
        pp.auto_exposure_bias = 1.0
        component.post_process_settings = pp
        for _ in range(3):
            component.capture_scene()
            unreal.AutomationLibrary.finish_loading_before_screenshot()
        write_png(path, unreal.RenderingLibrary.read_render_target(world, target, normalize=False), size, size)
    finally:
        actors.destroy_actor(cap)
        actors.destroy_actor(sun)


def run(args, out):
    result = {"pid": os.getpid(), "engine": unreal.SystemLibrary.get_engine_version()}
    if args["phase"] == "place":
        assert levels.new_level(MAP)
        mesh, _ = import_bundle(args["bundle"])
        actor = actors.spawn_actor_from_object(mesh, unreal.Vector(12, 16, 20), unreal.Rotator(yaw=17))
        actor.set_actor_label(LABEL)
        result["original"] = inspect(actor)
        if args.get("companion"):
            companion, _ = import_bundle(args["companion"])
            result["companion_mesh"] = companion.get_path_name()
            result["original_after_companion"] = inspect(actor)
        actor.static_mesh_component.set_material(names(mesh).index("rails"), rail_blue())
        assert levels.save_current_level()
    else:
        assert args["phase"] == "reopen" and levels.load_level(MAP)
        actor, = [a for a in actors.get_all_level_actors() if a.get_actor_label() == LABEL]
        if args.get("companion_mesh"):
            result["companion_mesh"] = args["companion_mesh"]
        picture(out / "rebound.png", actor)
    result["placed"] = inspect(actor)
    if "companion_mesh" in result:
        companion = unreal.EditorAssetLibrary.load_asset(result["companion_mesh"])
        result["companion_deck"] = asset_role(companion, "deck")
    return result


args = json.loads(os.environ["GREENWARE_GROUP_SLOTS"])
out = Path(args["out"])
try:
    result = run(args, out)
except Exception:
    result = {"error": traceback.format_exc()}
(out / f"{args['phase']}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
