"""Exercise real role references across a failed mesh revision and a successful one."""
import json
import os
from pathlib import Path
import sys
import traceback

import unreal

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "importers" / "greenware-unreal"))
from greenware_unreal import importer as gw

MAP = "/Game/Lamps/Stage"
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)


def readings():
    result = {}
    for actor in actors.get_all_level_actors():
        label = actor.get_actor_label()
        if label in ("station", "hut"):
            mesh = actor.static_mesh_component.static_mesh
            amber, = [m.material_interface for m in mesh.static_materials if str(m.material_slot_name) == "amber"]
            energy = unreal.MaterialEditingLibrary.get_material_instance_scalar_parameter_value(amber, "GlowStrength")
            result[label] = {"mesh": mesh.get_path_name(), "role": amber.get_path_name(), "strength": energy,
                             "id": actor.get_editor_property("actor_guid").to_string()}
    return result


def rejected(folder, where):
    previous = getattr(gw, where)

    def fail(*args, **kwargs):
        raise RuntimeError("interrupted " + where)

    try:
        setattr(gw, where, fail)
        gw.import_bundle(folder)
        raise AssertionError("expected interruption")
    except RuntimeError as exc:
        assert str(exc) == "interrupted " + where
    finally:
        setattr(gw, where, previous)


def run(args):
    report = {"pid": os.getpid(), "phase": args["phase"]}
    if args["phase"] == "place":
        assert levels.new_level(MAP)
        for i, key in enumerate(("station", "hut")):
            asset = gw.import_bundle(args["lit"]) if not i else gw.import_bundle(args["lit"], "/Game/Hut")
            actor = actors.spawn_actor_from_object(asset[0], unreal.Vector(0., i * 100., 0.))
            actor.set_actor_label(key)
        assert levels.save_current_level()
        report["initial"] = readings()
        for stage in ("_stage_mesh", "_save_mesh"):
            rejected(args["off"], stage)
            report[stage] = readings()
            assert report[stage] == report["initial"]
    else:
        assert levels.load_level(MAP)
        report["opened"] = readings()
        if args["phase"] == "apply":
            gw.import_bundle(args["off"])
            assert levels.save_current_level()
    report["scene"] = readings()
    return report


args = json.loads(os.environ["GW_LAMP"])
try:
    report = run(args)
except Exception:
    report = {"error": traceback.format_exc()}
Path(args["out"]).write_text(json.dumps(report), encoding="utf8")
