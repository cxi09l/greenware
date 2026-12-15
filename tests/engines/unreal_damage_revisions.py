"""A project-owned component and a chosen state on a switchable Blueprint."""
import json
import os
from pathlib import Path
import sys
import traceback

import unreal

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "importers/greenware-unreal"))
from greenware_unreal.importer import damage_pieces, import_bundle, set_damage  # noqa: E402

args = json.loads(os.environ["GREENWARE_DAMAGE_MAP"])
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
lib = unreal.SubobjectDataBlueprintFunctionLibrary
sds = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)


def names(bp):
    return {str(lib.get_variable_name(lib.get_data(h))): h for h in sds.k2_gather_subobject_data_for_blueprint(bp)}


def customer(bp, parent, name):
    handle, fail = sds.add_new_subobject(unreal.AddNewSubobjectParams(
        parent_handle=names(bp)[parent], new_class=unreal.SceneComponent, blueprint_context=bp))
    if str(fail):
        raise ValueError(str(fail))
    sds.rename_subobject(handle, unreal.Text(name))
    unreal.BlueprintEditorLibrary.compile_blueprint(bp)
    assert unreal.EditorAssetLibrary.save_loaded_asset(bp, only_if_is_dirty=False)
    assert name in names(bp)


def read(actor):
    states = damage_pieces(actor)
    mesh = states["intact"].static_mesh
    root = actor.get_actor_location()
    return {
        "active": [k for k, c in states.items() if c.is_visible()],
        "game": [k for k, c in states.items() if not c.get_editor_property("hidden_in_game")],
        "placement": actor.get_editor_property("actor_guid").to_string(),
        "position": [root.x, root.y, root.z],
        "mesh": mesh.get_path_name(),
        "width_cm": mesh.get_bounding_box().max.x - mesh.get_bounding_box().min.x,
        "project": [o.get_name() for o in actor.get_components_by_class(unreal.SceneComponent)
                    if o.get_name() == "PriceCard"],
    }


def run():
    if args["phase"] == "open":
        assert levels.load_level(args["map"])
        actor, = [a for a in actors.get_all_level_actors() if a.get_actor_label() == args["placement"]]
        return read(actor)
    assert levels.new_level(args["map"])
    first, renamed = args["first"], args["renamed"]
    # The direct importer can remove only its own component. Never take a customer's
    # matching component name, or orphan the customer's child when an old state goes.
    checks = {}
    for sample, owner in (("Clean", None), ("Name", "switch_case"), ("Below", "damage_intact")):
        dest = "/Game/Check" + sample
        bp, _ = import_bundle(first, dest)
        if owner:
            customer(bp, owner, "damage_whole" if sample == "Name" else "ProjectLabel")
        before = set(names(bp))
        try:
            import_bundle(renamed, dest)
        except ValueError as exc:
            checks[sample] = str(exc)
            assert owner and before == set(names(bp))
        else:
            assert not owner
            assert "damage_whole" in names(bp) and "damage_intact" not in names(bp)
            checks[sample] = sorted(names(bp))
    bp, _ = import_bundle(first)
    customer(bp, "switch_case", "PriceCard")
    actor = actors.spawn_actor_from_object(bp, unreal.Vector(315, 28, 88), unreal.Rotator(pitch=12, yaw=74))
    actor.set_actor_label(args["placement"])
    set_damage(actor, "broken")
    assert levels.save_current_level()
    return {**read(actor), "direct": checks}


try:
    report = run()
except Exception:
    report = {"error": traceback.format_exc()}
Path(args["output"]).write_text(json.dumps(report, indent=2), encoding="utf8")
