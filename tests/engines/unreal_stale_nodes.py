"""Runs inside a fresh Unreal editor for one phase of the stale-node test (NODE-NAMES).

GREENWARE_STALE_NODES holds JSON: {"phase", "bundle", "output", "project_under"}. Phases: `place` imports the
bundle and adds the project's own SceneComponent `ProjectLight` under the root, and, when `project_under` names a
component, the project's own `ProjectBadge` under it, then saves; `reimport` imports the bundle again and reports
any refusal; `reopen` only reads. Each phase reports the Blueprint's components: name, parent, Greenware's joint
tags, and the triangles of the mesh each holds.
"""
import json
import os
from pathlib import Path
import sys
import traceback

import unreal

importers = Path(__file__).resolve().parents[2] / "importers"
sys.path[:0] = [str(importers / "greenware-unreal")]
from greenware_unreal.importer import import_bundle  # noqa: E402

args = json.loads(os.environ["GREENWARE_STALE_NODES"])
sds = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
lib = unreal.SubobjectDataBlueprintFunctionLibrary


def components(bp) -> list:
    out = []
    for handle in sds.k2_gather_subobject_data_for_blueprint(bp):
        data = lib.get_data(handle)
        comp = lib.get_object(data)
        if not isinstance(comp, unreal.ActorComponent):
            continue  # the actor itself
        parent = str(lib.get_variable_name(lib.get_data(lib.get_parent_handle(data))))
        mesh = comp.get_editor_property("static_mesh") if isinstance(comp, unreal.StaticMeshComponent) else None
        out.append({"name": str(lib.get_variable_name(data)), "parent": parent,
                    "tags": [str(t) for t in comp.get_editor_property("component_tags") if str(t).startswith("greenware")],
                    "triangles": mesh.get_num_triangles(0) if mesh else None})
    return sorted(out, key=lambda c: c["name"])


def add_component(bp, parent_name: str, name: str) -> None:
    handles = sds.k2_gather_subobject_data_for_blueprint(bp)
    by_name = {str(lib.get_variable_name(lib.get_data(h))): h for h in handles}
    handle, fail = sds.add_new_subobject(unreal.AddNewSubobjectParams(
        parent_handle=by_name[parent_name], new_class=unreal.SceneComponent, blueprint_context=bp))
    if str(fail):
        raise RuntimeError(f"could not add {name}: {fail}")
    sds.rename_subobject(handle, unreal.Text(name))
    unreal.BlueprintEditorLibrary.compile_blueprint(bp)
    if not unreal.EditorAssetLibrary.save_loaded_asset(bp, only_if_is_dirty=False):
        raise RuntimeError("could not save the Blueprint")


report = {"phase": args["phase"], "pid": os.getpid(), "refused": None}
try:
    side = json.loads(next(Path(args["bundle"]).glob("*.gw.json")).read_text(encoding="utf-8"))
    path = f"/Game/Greenware/Assets/{side['asset']}/BP_{side['asset']}"
    if args["phase"] == "place":
        bp, _ = import_bundle(args["bundle"])
        add_component(bp, side["asset"], "ProjectLight")
        if args.get("project_under"):
            add_component(bp, args["project_under"], "ProjectBadge")
    elif args["phase"] == "reimport":
        before = components(unreal.EditorAssetLibrary.load_asset(path))
        try:
            import_bundle(args["bundle"])
        except Exception as e:  # noqa: BLE001 (the refusal is the report)
            report["refused"] = str(e)
        report["before"] = before
    report["components"] = components(unreal.EditorAssetLibrary.load_asset(path))
except Exception:  # noqa: BLE001
    report["error"] = traceback.format_exc()
Path(args["output"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
