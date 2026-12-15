"""Runs inside a dedicated Unreal editor process for one phase of the socket reimport check (M0-18).

place   - import the post (three attachment points) into a new map, place it, and give its mesh the project's
          own socket, socket_hook (no Greenware tag). Saved.
move    - reimport: one socket moved, one gone, one new. Greenware's sockets follow; the project's stays.
refuse  - reimport a bundle whose attachment point hook would take socket_hook: refused before any change. Then
          reimport the first bundle with its save made to fail: every socket goes back as it was.
reopen  - a fresh editor: what the saved mesh and the placed actor hold.
"""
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

MAP = "/Game/SocketGate/Placed"
LABEL = "Placed post"
assets = unreal.EditorAssetLibrary
levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def vec(v):
    return [round(v.x, 4), round(v.y, 4), round(v.z, 4)]


def scene(actor):
    comp = actor.static_mesh_component
    mesh = comp.static_mesh
    sockets = {}
    for tag in ("greenware", ""):
        for s in mesh.get_sockets_by_tag(tag):
            world = comp.get_socket_transform(s.socket_name, unreal.RelativeTransformSpace.RTS_WORLD)
            sockets[str(s.socket_name)] = {"tag": s.tag, "location_cm": vec(s.relative_location),
                                          "world_cm": vec(world.translation)}
    return {"actor_guid": actor.get_editor_property("actor_guid").to_string(), "mesh": mesh.get_path_name(),
            "actor_cm": vec(actor.get_actor_location()), "triangles": mesh.get_num_triangles(0), "sockets": sockets}


def run(args):
    phase = args["phase"]
    out = {"engine": unreal.SystemLibrary.get_engine_version(), "pid": os.getpid(), "phase": phase}
    if phase == "place":
        assert levels.new_level(MAP)
        mesh, _ = import_bundle(args["bundles"]["first"])
        hook = unreal.new_object(unreal.StaticMeshSocket, outer=mesh)
        hook.set_editor_property("socket_name", unreal.Name("socket_hook"))
        hook.set_editor_property("relative_location", unreal.Vector(0, -15, 40))
        mesh.add_socket(hook)
        mesh.modify()
        assert assets.save_loaded_asset(mesh, only_if_is_dirty=False)
        actor = actors.spawn_actor_from_object(mesh, unreal.Vector(30, -20, 0))
        actor.set_actor_label(LABEL)
        assert levels.save_current_level()
    else:
        assert levels.load_level(MAP)
        (actor,) = [a for a in actors.get_all_level_actors() if a.get_actor_label() == LABEL]
        out["before"] = scene(actor)
        if phase == "move":
            import_bundle(args["bundles"]["moved"])
        elif phase == "refuse":
            try:
                import_bundle(args["bundles"]["clash"])
                out["refused"] = None
            except ValueError as e:
                out["refused"] = str(e)
            with patch("greenware_unreal.importer._save_mesh", side_effect=OSError("simulated write failure")):
                try:
                    import_bundle(args["bundles"]["first"])  # would move side back and bring gone back
                    out["rollback"] = None
                except OSError as e:
                    out["rollback"] = str(e)
        assert levels.save_current_level()
    out["scene"] = scene(actor)
    return out


args = json.loads(os.environ["GREENWARE_SOCKET_GATE"])
try:
    result = run(args)
except Exception:
    result = {"error": traceback.format_exc()}
Path(args["output"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
