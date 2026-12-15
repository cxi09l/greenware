"""Reimport a shared Greenware asset inside a copied Unreal project and read its saved native state."""
import json
import os
from pathlib import Path, PurePosixPath
import sys

import unreal

sys.path.insert(0, str(Path(__file__).resolve().parent))
from greenware_unreal.bundle import read_asset
from greenware_unreal.gameplay import read_back
from greenware_unreal.greenware_name_contract import (UNREAL_TAG, compare_names, name_change_note,
                                                       name_contract, same_names)
from greenware_unreal.importer import _import_read, damage_pieces, set_damage
from greenware_unreal.name_baseline import native_names, verified_original


FINGERPRINT = "GreenwareRevisionFingerprint"


def transform(value):
    return [[round(getattr(v, axis), 5) for axis in axes] for v, axes in (
        (value.translation, "xyz"), (value.rotation, "xyzw"), (value.scale3d, "xyz"))]


def installed_asset(actor, asset):
    # Derive the destination from the actual placement, including custom importer destinations.
    cls_path = actor.get_class().get_path_name()
    if cls_path.endswith(f"/{asset}/BP_{asset}.BP_{asset}_C"):
        return unreal.EditorAssetLibrary.load_asset(cls_path.split(".")[0])
    if isinstance(actor, unreal.StaticMeshActor):
        mesh = actor.static_mesh_component.static_mesh
        if mesh and mesh.get_path_name().endswith(f"/{asset}/{asset}.{asset}"):
            return mesh
    return None


def select(request):
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    found = []
    for actor in actors.get_all_level_actors():
        if request.get("placement") and actor.get_actor_label() != request["placement"]:
            continue
        resource = installed_asset(actor, request["asset"])
        if resource:
            found.append((actor, resource))
    if len(found) != 1:
        names = ", ".join(a.get_actor_label() for a, _ in found)
        raise ValueError(f"Found {len(found)} matching rigid placements for {request['asset']}. "
                         f"Give the exact label of one placed Greenware actor. Matches: {names or 'none'}")
    return found[0]


def native_state(actor):
    observed = {}
    for part in actor.get_components_by_class(unreal.StaticMeshComponent):
        mesh = part.static_mesh
        if not mesh:
            continue
        observed[part.get_name()] = {
            "mesh": mesh.get_path_name(),
            "levels": [mesh.get_num_triangles(i) for i in range(mesh.get_num_lods())],
            "materials": [m.get_path_name() if m else None for m in part.get_materials()],
            "bounds_cm": [round(n, 4) for v in (mesh.get_bounding_box().min, mesh.get_bounding_box().max)
                          for n in (v.x, v.y, v.z)],
            "gameplay": read_back(mesh),
            "damage": [str(tag) for tag in part.get_editor_property("component_tags")
                       if str(tag).startswith("greenware_damage:")],
            "visible": part.is_visible(), "hidden_in_game": part.get_editor_property("hidden_in_game"),
            "sockets": {str(name): transform(part.get_socket_transform(name, unreal.RelativeTransformSpace.RTS_COMPONENT))
                        for name in part.get_all_socket_names()},
        }
    return observed


def run(request):
    levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not levels.load_level(request["map_path"]):
        raise ValueError(f"Could not open map {request['map_path']}")
    actor, resource = select(request)
    package = resource.get_path_name().split(".")[0]
    guid = actor.get_editor_property("actor_guid").to_string()
    name_changes = []
    if request["phase"] == "update":
        destination = str(PurePosixPath(package).parent.parent)
        bundle = read_asset(Path(request["bundle"]))
        sidecar = bundle.sidecar
        if sidecar["asset"] != request["asset"] or sidecar["fingerprint"] != request["fingerprint"]:
            raise ValueError("The requested revision changed. Retry with the complete bundle.")
        library = unreal.EditorAssetLibrary
        installed = library.get_metadata_tag(resource, UNREAL_TAG)
        proposed = name_contract(sidecar)
        if request.get("original"):
            earlier = verified_original(actor, resource, request["original"], sidecar,
                                        library.get_metadata_tag(resource, FINGERPRINT))
            if installed and not same_names(earlier, json.loads(installed)):
                raise ValueError("The original bundle's contract names differ from the installed revision")
        elif installed:
            earlier = json.loads(installed)
        else:
            earlier = native_names(actor, resource, proposed)
        name_changes = compare_names(earlier, proposed)
        states = damage_pieces(actor)
        selected = [name for name, part in states.items() if part.is_visible()]
        try:
            assembly = bool(sidecar.get("joints") or sidecar.get("gameplay", {}).get("damage"))
            if sidecar.get("skeleton") or assembly != isinstance(resource, unreal.Blueprint):
                raise ValueError("The revision changes the kind of placed asset. Keep its rigid mesh or assembly.")
            if any(change["breaking"] and change["kind"] in {"attachment", "joint", "material_role", "damage"}
                   for change in name_changes):
                raise ValueError("The revision changes an installed attachment, joint, material role or damage state name. "
                                 "Keep the installed names or import the revision as a new placement.")
            if states and (len(selected) != 1 or any(
                    part.is_visible() == part.get_editor_property("hidden_in_game") for part in states.values())):
                raise ValueError("The game and editor must show the same single damage state. "
                                 "Choose it with set_damage before updating.")
            if states.keys() - proposed.get("damage", {}).keys():
                raise ValueError("The revision removes a placed damage state. Keep its name or import separately.")
            revised, sidecar = _import_read(bundle, destination)
        except ValueError as exc:
            if name_changes:
                raise ValueError(str(exc) + name_change_note(name_changes)) from exc
            raise
        if revised.get_path_name() != resource.get_path_name():
            raise ValueError("The revised asset did not replace the selected shared package")
        if selected:
            # Compiling the Blueprint may reconstruct the placed actor's components.
            actor, _ = select(request)
            actor.modify()
            for component in damage_pieces(actor).values():
                component.modify()
            set_damage(actor, selected[0])
        unreal.EditorAssetLibrary.set_metadata_tag(revised, FINGERPRINT, sidecar["fingerprint"])
        if not unreal.EditorAssetLibrary.save_loaded_asset(revised, only_if_is_dirty=False) or not levels.save_current_level():
            raise ValueError("Unreal could not save the revised shared asset and map")
        actor, resource = select(request)
        if actor.get_editor_property("actor_guid").to_string() != guid:
            raise ValueError("The reimport replaced the placed actor")
    observed = native_state(actor)
    if not observed:
        raise ValueError("The selected placement contains no readable static meshes")
    changes = {"shared_asset": package, "meshes": sorted({obj["mesh"] for obj in observed.values()})}
    if pieces := damage_pieces(actor):
        shown = [name for name, part in pieces.items() if part.is_visible()]
        if (len(shown) != 1 or any(part.is_visible() == part.get_editor_property("hidden_in_game")
                                   for part in pieces.values())):
            raise ValueError("Save exactly one active damage state for the game and the editor")
        changes["damage"] = shown[0]
    if name_changes:
        changes["name_changes"] = name_changes
    return {"placement": actor.get_actor_label(), "root": guid, "root_transform": transform(actor.get_actor_transform()),
            "native_state": observed, "fingerprint": unreal.EditorAssetLibrary.get_metadata_tag(resource, FINGERPRINT),
            "changes": changes,
            "pid": os.getpid(), "engine_version": unreal.SystemLibrary.get_engine_version()}


if __name__ == "__main__":
    request = json.loads(Path(os.environ["GREENWARE_UPDATE_REQUEST"]).read_bytes())
    try:
        result = run(request)
    except Exception as exc:
        Path(request["receipt"]).write_text(json.dumps({"error": str(exc)}), encoding="utf-8")
        raise
    Path(request["receipt"]).write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
