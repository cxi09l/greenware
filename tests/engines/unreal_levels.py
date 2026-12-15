"""Runs inside a dedicated Unreal editor process for one phase of the far-level reimport check (M0-16).

place   - import the potted reeds (four levels) into a new map and place them. Saved.
fewer   - reimport a build with two levels: the mesh drops to two, with the screen sizes the rule gives.
refuse  - reimport the four-level build with its save made to fail: the levels and screen sizes go back.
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

MAP = "/Game/LevelGate/Placed"
LABEL = "Placed reeds"
levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
meshes = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)


def scene(actor):
    mesh = actor.static_mesh_component.static_mesh
    return {"actor_guid": actor.get_editor_property("actor_guid").to_string(), "mesh": mesh.get_path_name(),
            "lods": mesh.get_num_lods(), "triangles": [mesh.get_num_triangles(i) for i in range(mesh.get_num_lods())],
            "screen_sizes": [round(float(s), 7) for s in meshes.get_lod_screen_sizes(mesh)],
            "sphere_radius_cm": round(mesh.get_bounds().sphere_radius, 4)}


def run(args):
    phase = args["phase"]
    out = {"engine": unreal.SystemLibrary.get_engine_version(), "pid": os.getpid(), "phase": phase}
    if phase == "place":
        assert levels.new_level(MAP)
        mesh, _ = import_bundle(args["bundles"]["four"])
        actor = actors.spawn_actor_from_object(mesh, unreal.Vector(0, 0, 0))
        actor.set_actor_label(LABEL)
        assert levels.save_current_level()
    else:
        assert levels.load_level(MAP)
        (actor,) = [a for a in actors.get_all_level_actors() if a.get_actor_label() == LABEL]
        out["before"] = scene(actor)
        if phase == "fewer":
            import_bundle(args["bundles"]["two"])
        elif phase == "refuse":
            with patch("greenware_unreal.importer._save_mesh", side_effect=OSError("simulated write failure")):
                try:
                    import_bundle(args["bundles"]["four"])  # would bring back four levels and their sizes
                    out["rollback"] = None
                except OSError as e:
                    out["rollback"] = str(e)
        assert levels.save_current_level()
    out["scene"] = scene(actor)
    return out


args = json.loads(os.environ["GREENWARE_LEVEL_GATE"])
try:
    result = run(args)
except Exception:
    result = {"error": traceback.format_exc()}
Path(args["output"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
