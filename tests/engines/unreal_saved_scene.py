"""Runs inside a dedicated Unreal editor process for one phase of the saved-scene regression."""
import json
import os
from pathlib import Path
import sys
import traceback
from unittest.mock import patch

import unreal

importers = Path(__file__).resolve().parents[2] / "importers"
sys.path[:0] = [str(importers / "greenware-unreal"), str(importers / "shared")]
from greenware_unreal.importer import import_bundle
from greenware_unreal.image import write_png

MAP = "/Game/SceneGate/Placed"
LABEL = "Placed greenware box"


def vector(v):
    return [round(c, 5) for c in (v.x, v.y, v.z)]


def scene(actor):
    comp = actor.static_mesh_component
    mesh = comp.static_mesh
    box = mesh.get_bounding_box()
    rot = actor.get_actor_rotation()
    override, = comp.get_editor_property("override_materials")
    assert comp.get_material(0) == override
    return {"actor": actor.get_path_name(), "guid": actor.get_editor_property("actor_guid").to_string(),
            "mesh": mesh.get_path_name(), "override": override.get_path_name(),
            "location_cm": vector(actor.get_actor_location()), "scale": vector(actor.get_actor_scale3d()),
            "rotation_deg": [round(v, 5) for v in (rot.pitch, rot.yaw, rot.roll)],
            "size_cm": vector(box.max - box.min), "triangles": mesh.get_num_triangles(0)}


def picture(path, actors):
    """A fixed lens and location for all three revisions, drawing the placed actor from the map."""
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    eye = unreal.Vector(145, -190, 145)
    aim = unreal.Vector(17, -23, 52)
    capture = actors.spawn_actor_from_class(unreal.SceneCapture2D, eye,
                                            unreal.MathLibrary.find_look_at_rotation(eye, aim), transient=True)
    sun = actors.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 200),
                                        unreal.Rotator(pitch=-50, yaw=140), transient=True)
    try:
        sun.light_component.set_intensity(5)
        component = capture.capture_component2d
        component.fov_angle = 38
        target = unreal.RenderingLibrary.create_render_target2d(
            world, 384, 384, unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
        component.texture_target = target
        component.capture_source = unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR
        component.capture_every_frame = False
        pp = component.post_process_settings
        pp.override_auto_exposure_method = True
        pp.auto_exposure_method = unreal.AutoExposureMethod.AEM_MANUAL
        pp.override_auto_exposure_bias = True
        pp.auto_exposure_bias = 1.0
        component.post_process_settings = pp
        for _ in range(3):
            component.capture_scene()
            unreal.AutomationLibrary.finish_loading_before_screenshot()
        pixels = unreal.RenderingLibrary.read_render_target(world, target, normalize=False)
        write_png(path, pixels, 384, 384)
    finally:
        actors.destroy_actor(capture)
        actors.destroy_actor(sun)


def run(args):
    phase = args["phase"]
    bundles = args["bundles"]
    levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    receipt = {"phase": phase, "engine": unreal.SystemLibrary.get_engine_version()}
    if phase == "place_A":
        assert levels.new_level(MAP)
        mesh, _ = import_bundle(bundles["A"])
        actor = actors.spawn_actor_from_object(mesh, unreal.Vector(17, -23, 41),
                                               unreal.Rotator(roll=5, pitch=10, yaw=25))
        actor.set_actor_label(LABEL)
        actor.set_actor_scale3d(unreal.Vector(1.25, 0.8, 1.1))
        material = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            "ProjectMaterial", "/Game/SceneGate", unreal.Material, unreal.MaterialFactoryNew())
        mel = unreal.MaterialEditingLibrary
        colour = mel.create_material_expression(material, unreal.MaterialExpressionConstant3Vector)
        colour.set_editor_property("constant", unreal.LinearColor(0.07, 0.45, 0.75, 1.0))
        mel.connect_material_property(colour, "", unreal.MaterialProperty.MP_BASE_COLOR)
        mel.recompile_material(material)
        assert unreal.EditorAssetLibrary.save_loaded_asset(material)
        actor.static_mesh_component.set_material(0, material)
    else:
        assert levels.load_level(MAP)
        actor, = [actor for actor in actors.get_all_level_actors() if actor.get_actor_label() == LABEL]
        before = scene(actor)
        prior = actor.static_mesh_component.static_mesh
        if phase == "reject_B":
            try:
                import_bundle(bundles["B"])
            except FileNotFoundError:
                receipt["rejected"] = "missing level GLB"
            else:
                raise AssertionError("accepted an incomplete revision")
            assert prior == actor.static_mesh_component.static_mesh
            assert scene(actor) == before
            # Also exercise rollback after Unreal has applied the changed geometry in memory.
            with patch("greenware_unreal.importer._save_mesh", side_effect=OSError("simulated write failure")):
                try:
                    import_bundle(bundles["C"])
                except OSError as exc:
                    assert str(exc) == "simulated write failure"
                else:
                    raise AssertionError("save failure was ignored")
            assert prior == actor.static_mesh_component.static_mesh and scene(actor) == before
            receipt["rollback"] = "save failure injected after copying native mesh"
        elif phase == "apply_C":
            receipt["before"] = before
            picture(Path(args["output"]).with_name("reopened_after_B.png"), actors)
            revised, _ = import_bundle(bundles["C"])
            assert revised == prior == actor.static_mesh_component.static_mesh
        elif phase != "reopen_C":
            raise ValueError(phase)
    if phase != "reopen_C":
        assert levels.save_current_level()
    if phase in ("place_A", "reopen_C"):
        picture(Path(args["output"]).with_suffix(".png"), actors)
    return {**receipt, "scene": scene(actor)}


args = json.loads(os.environ["GREENWARE_SCENE_GATE"])
try:
    result = run(args)
except Exception:
    result = {"error": traceback.format_exc()}
Path(args["output"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
