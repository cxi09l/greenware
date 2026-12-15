"""Unreal side of compare_mallotus.py. Runs only in its throwaway commandlet project."""
import json
import os
from pathlib import Path
import sys
import traceback

import unreal

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "importers/greenware-unreal"))
from greenware_unreal.image import write_png
from greenware_unreal.importer import import_bundle


SIZE = 2048


def corners(mesh, level):
    """Untransformed local positions from the render buffers, including simplified levels."""
    copy = unreal.DynamicMesh()
    read = unreal.GeometryScriptMeshReadLOD()
    read.lod_type = unreal.GeometryScriptLODType.RENDER_DATA
    read.lod_index = level
    options = unreal.GeometryScriptCopyMeshFromAssetOptions()
    unreal.GeometryScript_AssetUtils.copy_mesh_from_static_mesh_v2(mesh, copy, options, read)
    q = unreal.GeometryScript_MeshQueries
    expected = mesh.get_num_triangles(level)
    if copy.get_triangle_count() != expected:
        raise RuntimeError(f"Could not read every triangle at level {level}")
    points, slots = [], set()
    slot_count = len(mesh.static_materials)
    for face in range(q.get_num_triangle_i_ds(copy)):
        positions = q.get_triangle_positions(copy, face)
        if any(v is False for v in positions):
            continue  # Dynamic meshes can have gaps in their face IDs.
        triangle = [[v.x, v.y, v.z] for v in positions if isinstance(v, unreal.Vector)]
        material = unreal.GeometryScript_Materials.get_triangle_material_id(copy, face)
        slot = next((v for v in material if type(v) is int), -1)
        if len(triangle) != 3 or any(v is False for v in material) or not 0 <= slot < slot_count:
            raise RuntimeError(f"Could not read face {face} at level {level}")
        points.extend(triangle)
        slots.add(slot)
    return points, dict(triangles=expected, sections=mesh.get_num_sections(level), slots=sorted(slots))


def neutral():
    """Use one opaque emissive material on both. No missing game materials or wind can bias the outlines."""
    mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
        "M_Outline", "/Game/Lab", unreal.Material, unreal.MaterialFactoryNew())
    mat.set_editor_property("two_sided", True)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    edit = unreal.MaterialEditingLibrary
    color = edit.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -200, 0)
    color.set_editor_property("constant", unreal.LinearColor(0.55, 0.83, 0.57, 1))
    if not edit.connect_material_property(color, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR):
        raise RuntimeError("Could not connect the neutral canopy material")
    edit.recompile_material(mat)
    return mat


def draw(actors, world, pose, path):
    eye = unreal.Vector(*pose["position_cm"])
    rotation = unreal.Rotator(roll=0, yaw=pose["yaw_deg"], pitch=pose["pitch_deg"])
    camera = actors.spawn_actor_from_class(unreal.SceneCapture2D, eye, rotation)
    cap = camera.capture_component2d
    cap.fov_angle = pose["fov_deg"]
    target = unreal.RenderingLibrary.create_render_target2d(
        world, SIZE, SIZE, unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB, unreal.LinearColor(0, 0, 0, 1))
    cap.texture_target = target
    cap.capture_source = unreal.SceneCaptureSource.SCS_FINAL_TONE_CURVE_HDR
    cap.capture_every_frame = False
    post = cap.post_process_settings
    post.override_auto_exposure_method = True
    post.auto_exposure_method = unreal.AutoExposureMethod.AEM_MANUAL
    post.override_auto_exposure_bias = True
    post.auto_exposure_bias = 0
    cap.post_process_settings = post
    for _ in range(3):
        cap.capture_scene()
        unreal.AutomationLibrary.finish_loading_before_screenshot()
    pixels = unreal.RenderingLibrary.read_render_target(world, target, normalize=False)
    if len(pixels) != SIZE * SIZE:
        raise RuntimeError(f"Incomplete capture for {path.name}: {len(pixels)} pixels")
    write_png(path, pixels, SIZE, SIZE)
    actors.destroy_actor(camera)
    unreal.RenderingLibrary.release_render_target2d(target)


def run(args, out):
    game = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
    if (game != Path(args["raw"]).parent.resolve() or not game.name.startswith("lab-")
            or not (game / "GreenwareLab.uproject").is_file()):
        raise RuntimeError("This is not the scratch project.")
    loaded = []
    ref = unreal.EditorAssetLibrary.load_asset("/Game/Lab/SM_Mallotus_0")
    plant, _ = import_bundle(args["bundle"], destination="/Game/Greenware/MatrixAssets", loaded=loaded)
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for actor in actors.get_all_level_actors():
        actors.destroy_actor(actor)
    mat = neutral()
    report = {"loaded": loaded, "captures": [], "engine": unreal.SystemLibrary.get_engine_version(),
              "render_meshes": {}}
    components = []
    for name, mesh, x in (("reference", ref, -250), ("greenware", plant, 250)):
        if not isinstance(mesh, unreal.StaticMesh) or mesh.get_num_lods() != 4:
            raise RuntimeError(f"{name} needs four static levels")
        levels = [corners(mesh, level) for level in range(4)]
        report[name] = [points for points, _ in levels]
        report["render_meshes"][name] = [stats for _, stats in levels]
        actor = actors.spawn_actor_from_object(mesh, unreal.Vector(x, 0, 0))
        component = actor.get_component_by_class(unreal.StaticMeshComponent)
        component.set_mobility(unreal.ComponentMobility.MOVABLE)
        for slot in range(component.get_num_materials()):
            component.set_material(slot, mat)
        components.append(component)
    for level in range(4):
        for component in components:
            component.set_forced_lod_model(level + 1)
            if component.get_editor_property("forced_lod_model") != level + 1:
                raise RuntimeError(f"Could not select level {level}")
        for view, pose in args["cameras"].items():
            filename = f"{view}-{level}.png"
            draw(actors, world, pose, out / filename)
            report["captures"].append(dict(level=level, picture=filename, camera=pose,
                                           reference_cm=[-250, 0, 0], greenware_cm=[250, 0, 0]))
    Path(args["raw"]).write_text(json.dumps(report, allow_nan=False), encoding="utf-8")


if "GREENWARE_LAB" in os.environ:
    args = json.loads(os.environ["GREENWARE_LAB"])
    out = Path(args["out"])
    try:
        run(args, out)
    except Exception:
        (out / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
