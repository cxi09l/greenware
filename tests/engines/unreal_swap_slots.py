"""M1-51 in Unreal, one phase per editor process, for tests/engines/test_swap_slots_engines.py.

    UnrealEditor-Cmd <project> -ExecutePythonScript=unreal_swap_slots.py ...
with GREENWARE_SWAP_SLOTS='{"phase": ..., "bundles": {"A": ..., "B": ...}, "at": ..., "output": ...}'.

place  - a new level; the skier (bundle A) imported through greenware-unreal and placed with place_character: one actor,
         whose swap-slot components follow the body's pose. The body plays the test clip with both jackets shown,
         jacket_b is hidden, the clip goes on to its combined pose; each skinned component is recorded and drawn;
         the level is saved.
reopen - a new process: the level loaded and recorded again. Then the revised skier (bundle B, another fingerprint) is
         imported: the placed copy must keep its character, and the import must say so; bundle A again must be kept
         as it is, since the level uses it. Last, the level and both characters are taken away, so the matrix's
         project is as it was."""
import json
import os
from pathlib import Path
import sys
import traceback

import unreal

importers = Path(__file__).resolve().parents[2] / "importers"
sys.path[:0] = [str(importers / "greenware-unreal"), str(importers / "shared")]
from greenware_unreal.importer import SWAP_NOTICE_TAG, SWAP_SLOTS_TAG, import_bundle, place_character, placed_slots  # noqa: E402
from greenware_unreal.image import write_png  # noqa: E402

MAP = "/Game/SwapSlotsTest/Placed"
BLANK = "/Game/SwapSlotsTest/Blank"
LABEL = "Placed skier"
PLACE = unreal.Vector(75, 25, 0)  # the program's (0.75, -0.25, 0) in Unreal's frame, in centimetres


def vec(v):
    return [v.x, v.y, v.z]


def read(comp):
    points = unreal.GreenwareSkinProbeLibrary.read_skin_vertices(comp)
    if not points:
        raise RuntimeError(f"the skin probe read no vertices from {comp.get_name()}")
    return [vec(p) for p in points]


def mesh_of(comp):
    return comp.get_skeletal_mesh_asset() if hasattr(comp, "get_skeletal_mesh_asset") else comp.skeletal_mesh


def leader_of(comp):
    for name in ("leader_pose_component", "master_pose_component"):
        try:
            return comp.get_editor_property(name)
        except Exception:  # noqa: BLE001 (the other name, in this version)
            continue
    return None


def pose(body, slots, at):
    # Read the binding as placed or loaded. Never repair it in the measurement.
    for name, comp in slots.items():
        if leader_of(comp) != body:
            raise AssertionError(f"{name} lost its leader before posing")
    body.set_position(float(at), False)


def record(actor, at):
    slots = placed_slots(actor)
    body = next(c for c in actor.get_components_by_class(unreal.SkeletalMeshComponent) if c not in slots.values())
    original_leaders = {name: leader_of(c) == body for name, c in slots.items()}
    assert all(original_leaders.values()), original_leaders
    clip = next(a for a in (unreal.EditorAssetLibrary.load_asset(p) for p in unreal.EditorAssetLibrary.list_assets(
        mesh_of(body).get_path_name().rsplit("/", 1)[0], recursive=False)) if isinstance(a, unreal.AnimSequence))
    body.play_animation(clip, False)
    body.stop()
    every = [(None, body)] + sorted(slots.items())
    shown = {name: comp.is_visible() for name, comp in every}
    for _, comp in every:  # a hidden component is shown while it is read
        comp.set_visibility(True, False)
    if not all(shown.values()):
        # A hidden component reopened from disk has no render object yet. An explicit capture
        # flushes Unreal's deferred updates without changing or rebuilding the placed character.
        actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        capture = actors.spawn_actor_from_class(unreal.SceneCapture2D, PLACE, transient=True)
        try:
            capture.capture_component2d.capture_every_frame = False
            capture.capture_component2d.capture_scene()
        finally:
            actors.destroy_actor(capture)
    pose(body, slots, 0.0)
    rest = {name: read(comp) for name, comp in every}
    pose(body, slots, at)
    posed = {name: read(comp) for name, comp in every}
    for name, comp in every:
        comp.set_visibility(shown[name], False)
    objects = []
    for name, comp in every:
        mesh = mesh_of(comp)
        objects.append({"object": comp.get_name(), "slot": name, "mesh": mesh.get_name(), "visible": shown[name],
                        "skeleton": mesh.get_editor_property("skeleton").get_path_name(),
                        "leader": leader_of(comp).get_name() if name and leader_of(comp) else None,
                        "joints": [str(comp.get_bone_name(i)) for i in range(comp.get_num_bones())],
                        "rest": rest[name], "posed": posed[name]})
    for _, comp in every:  # draw the pose just read
        if comp.is_visible():
            read(comp)
    return {"engine": unreal.SystemLibrary.get_engine_version(), "pid": os.getpid(), "at": at,
            "actor": actor.get_actor_label(), "placed": vec(actor.get_actor_location()), "objects": objects,
            "original_leaders": original_leaders}


def picture(path, actors):
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    aim = PLACE + unreal.Vector(0, 0, 55)
    eye = aim + unreal.Vector(-110, 200, 120)
    capture = actors.spawn_actor_from_class(unreal.SceneCapture2D, eye,
                                            unreal.MathLibrary.find_look_at_rotation(eye, aim), transient=True)
    sun = actors.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 300),
                                        unreal.Rotator(pitch=-50, yaw=215), transient=True)
    fill = actors.spawn_actor_from_class(unreal.DirectionalLight, eye,
                                         unreal.MathLibrary.find_look_at_rotation(eye, aim), transient=True)
    try:
        sun.light_component.set_intensity(4)
        fill.light_component.set_cast_shadows(False)
        fill.light_component.set_intensity(2.5)
        component = capture.capture_component2d
        component.fov_angle = 39.6
        target = unreal.RenderingLibrary.create_render_target2d(world, 512, 512,
                                                                unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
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
        write_png(path, unreal.RenderingLibrary.read_render_target(world, target, normalize=False), 512, 512)
    finally:
        actors.destroy_actor(capture)
        actors.destroy_actor(fill)
        actors.destroy_actor(sun)


def run(args):
    phase, bundles, at = args["phase"], args["bundles"], float(args["at"])
    levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    library = unreal.EditorAssetLibrary
    out = Path(args["output"])
    if phase == "place":
        assert levels.new_level(MAP)
        skm, _ = import_bundle(bundles["A"])
        actor, body, slots = place_character(skm, PLACE, LABEL)
        # No saved package refers to this character yet. Add a project asset in the same folder.
        folder = skm.get_path_name().rsplit("/", 1)[0]
        local = library.duplicate_asset("/Engine/BasicShapes/Cube", folder + "/LocalMarker")
        assert local and library.save_loaded_asset(local, only_if_is_dirty=False)
        before = library.get_metadata_tag(skm, SWAP_SLOTS_TAG)
        library.remove_metadata_tag(skm, SWAP_SLOTS_TAG)
        try:
            import_bundle(bundles["A"])
        except ValueError as exc:
            assert "new destination" in str(exc), str(exc)
        else:
            raise AssertionError("an incomplete slotted character allowed replacement")
        finally:
            library.set_metadata_tag(skm, SWAP_SLOTS_TAG, before)
        same, _ = import_bundle(bundles["A"])
        assert same == skm and mesh_of(body) == skm and library.load_asset(folder + "/LocalMarker") == local
        pose(body, slots, at / 2)  # the armature playing, both jackets shown
        slots["jacket_b"].set_visibility(False, False)
        result = record(actor, at)
        result["unsaved_reuse"] = True
        picture(out.with_suffix(".png"), actors)
        assert levels.save_current_level()
        return result
    assert levels.load_level(MAP)
    (actor,) = [a for a in actors.get_all_level_actors() if a.get_actor_label() == LABEL]
    result = record(actor, at)
    picture(out.with_suffix(".png"), actors)
    body = next(c for c in actor.get_components_by_class(unreal.SkeletalMeshComponent)
                if c not in placed_slots(actor).values())
    first = mesh_of(body).get_path_name()
    revised, _ = import_bundle(bundles["B"])
    again, _ = import_bundle(bundles["A"])
    assert library.does_asset_exist(first.rsplit("/", 1)[0] + "/LocalMarker")
    result["revise"] = {
        "placed_mesh": first,
        "placed_mesh_after": mesh_of(body).get_path_name(),
        "revised_mesh": revised.get_path_name(),
        "first_folder_kept": library.does_directory_exist(first.rsplit("/", 1)[0]),
        "notice": library.get_metadata_tag(revised, SWAP_NOTICE_TAG),
        "again_mesh": again.get_path_name(),
        "again_notice": library.get_metadata_tag(again, SWAP_NOTICE_TAG),
    }
    # Take it all away again: the matrix's project is shared.
    assert levels.new_level(BLANK)
    library.delete_asset(MAP)
    for folder in {first.rsplit("/", 1)[0], revised.get_path_name().rsplit("/", 1)[0]}:
        library.delete_directory(folder)
    return result


args = json.loads(os.environ["GREENWARE_SWAP_SLOTS"])
try:
    result = run(args)
except Exception:
    result = {"error": traceback.format_exc()}
Path(args["output"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
