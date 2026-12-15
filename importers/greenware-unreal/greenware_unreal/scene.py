"""Place a static scene in the current Unreal map. Save the map in the editor when ready."""
from __future__ import annotations

import math
from pathlib import Path
import re
from uuid import uuid4

import unreal

from .bundle import AssetInput
from .greenware_scene import read_scene
from .importer import ROOT, _import_read, check_roles, to_unreal, to_unreal_rotation

MESH_TAG = "GreenwareSceneMesh"
COMPONENT_TAG = "GreenwareInstances"


def _groups(side, glb, assets):
    """Preflight the whole scene before creating a single package."""
    for row, (asset, levels) in zip(side["assets"], assets):
        if (asset.get("skeleton") or asset.get("joints") or
                any(len(g.json["meshes"]) != 1 or g.json.get("skins") for g in levels)):
            raise ValueError(f"{row['bundle']} moves or has a skeleton. For an instanced scene use only static "
                             f"assets. Import {row['bundle']} separately with import_bundle.")
    check_roles([g for _, levels in assets for g in levels])
    nodes = glb.nodes()
    roots = set(glb.json["scenes"][glb.json["scene"]]["nodes"])
    groups = [[] for _ in assets]
    for i, place in enumerate(side["placements"]):
        n, a = place["node"], place["asset"]
        if (type(a) is not int or not 0 <= a < len(assets) or type(n) is not int or not 0 <= n < len(nodes)
                or n not in roots):
            raise ValueError("Invalid scene node or asset. Rebuild the scene.")
        roots.remove(n)
        node = nodes[n]
        label = place.get("key") or f"{assets[a][0]['asset']}.{i}"
        pos, q = node["translation"], node["rotation"]
        raw = glb.json["nodes"][n]
        if (node["name"] != label or node["parent"] is not None or node["mesh"] != a
                or any(k in raw for k in ("scale", "matrix", "skin")) or len(pos) != 3 or len(q) != 4
                or not all(math.isfinite(v) for v in pos + q) or abs(math.hypot(*q) - 1.) > 1.e-5):
            raise ValueError(f"Invalid scene transform or mesh for {label}. Rebuild the scene.")
        groups[a].append((i, n, label, unreal.Transform(location=to_unreal(pos), rotation=to_unreal_rotation(q))))
    if roots or any(not group or len(group) != row["placed"] for group, row in zip(groups, side["assets"])):
        raise ValueError("The placement counts or scene roots differ. Rebuild the scene.")
    return groups


def _add(parent, name, mesh, rows):
    objects = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    library = unreal.SubobjectDataBlueprintFunctionLibrary
    handle, fail = objects.add_new_subobject(unreal.AddNewSubobjectParams(
        parent_handle=parent, new_class=unreal.InstancedStaticMeshComponent))
    if not library.is_handle_valid(handle):
        raise RuntimeError(f"Unreal could not create the instances of {name}: {fail}")
    objects.rename_subobject(handle, unreal.Text(name))
    component = library.get_object(library.get_data(handle))
    component.set_static_mesh(mesh)
    if component.static_mesh != mesh:
        raise RuntimeError(f"Could not bind {name}")
    transforms = [xf for _, _, _, xf in rows]
    component.add_instances(transforms, False, False)
    if component.get_instance_count() != len(rows):
        raise RuntimeError(f"{name} lost placements")
    component.set_editor_property("component_tags", [unreal.Name(COMPONENT_TAG)] +
                                  [unreal.Name(f"gw.{i}.{n}.{label}") for i, n, label, _ in rows])
    component.modify()


def import_scene(bundle_dir: str, destination: str = f"{ROOT}/Scenes", loaded=None):
    """Create one actor, one instanced component per asset variant, one mesh shared by its copies.
    A new import uses its own packages. It never clears, saves or replaces the current level."""
    folder = Path(bundle_dir)
    _, side, glb, assets = read_scene(folder, loaded, levels=True)
    groups = _groups(side, glb, assets)
    if not re.fullmatch(r"/Game(?:/[A-Za-z0-9_-]+)*", destination):
        raise ValueError("Choose a destination such as /Game/Greenware/Scenes")
    library = unreal.EditorAssetLibrary
    root = f"{destination}/{side['scene']}_{uuid4().hex[:10]}"
    if library.does_directory_exist(root):
        raise ValueError(f"Scene folder {root} already exists. Import again to choose a fresh folder.")
    meshes = []
    for i, (asset, levels) in enumerate(assets):
        mesh, _ = _import_read(AssetInput(asset, levels), f"{root}/A{i}")
        library.set_metadata_tag(mesh, MESH_TAG, str(i))
        if not library.save_loaded_asset(mesh, only_if_is_dirty=False):
            raise RuntimeError(f"Could not save {mesh.get_path_name()}")
        meshes.append(mesh)

    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    actor = actors.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(0., 0., 0.))
    try:
        actor.set_actor_label(side["scene"])
        objects = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
        library = unreal.SubobjectDataBlueprintFunctionLibrary
        handles = objects.k2_gather_subobject_data_for_instance(actor)
        parent = next(h for h in handles if library.get_object(library.get_data(h)) == actor.static_mesh_component)
        for i, mesh in enumerate(meshes):
            _add(parent, f"GW_{i}_{mesh.get_name()}", mesh, groups[i])
        actor.modify()
        return actor
    except Exception:
        actors.destroy_actor(actor)
        raise


def _world(xf):
    """Columns of the actual instance-to-world transform, including any scale and parent motion."""
    p = xf.transform_location(unreal.Vector(0., 0., 0.))
    axes = [(xf.transform_location(unreal.Vector(*v)) - p) / 100.
            for v in ((100., 0., 0.), (0., 100., 0.), (0., 0., 100.))]
    return [[getattr(v, k) for v in [*axes, p]] for k in "xyz"] + [[0., 0., 0., 1.]]


def inspect_scene(actor):
    """Report the native component and mesh bindings, counts and world records of a placed scene."""
    rows, geometries, components = {}, {}, []
    native = actor.get_components_by_class(unreal.InstancedStaticMeshComponent)
    for comp in sorted(native, key=lambda item: item.get_name()):
        tags = [str(t) for t in comp.get_editor_property("component_tags")]
        if not tags or tags[0] != COMPONENT_TAG:
            continue
        mesh = comp.static_mesh
        path = mesh.get_path_name()
        index = int(unreal.EditorAssetLibrary.get_metadata_tag(mesh, MESH_TAG))
        gid = geometries.setdefault(path, len(geometries))
        count = comp.get_instance_count()
        if len(tags) != count + 1:
            raise ValueError(f"{comp.get_name()} has {count} instances and {len(tags) - 1} recorded names")
        components.append({"component": comp.get_name(), "instances": count, "asset": index, "mesh": path,
                           "materials": [comp.get_material(i).get_path_name() for i in range(comp.get_num_materials())],
                           "triangles": [mesh.get_num_triangles(i) for i in range(mesh.get_num_lods())]})
        for slot, tag in enumerate(tags[1:]):
            prefix, order, node, name = tag.split(".", 3)
            if prefix != "gw" or int(order) in rows:
                raise ValueError(f"Invalid or duplicate placement {tag}")
            xf = comp.get_instance_transform(slot, True)
            rows[int(order)] = {"name": name, "node": int(node), "world": _world(xf), "meshes": [index],
                                "triangles": mesh.get_num_triangles(0), "geometry": [gid], "rigs": []}
    center, extent = actor.get_actor_bounds(False)
    return {"asset": actor.get_actor_label(), "instances": sorted(components, key=lambda c: c["asset"]),
            "placements": [rows[i] for i in range(len(rows))],
            "bounds": {"min": [getattr(center - extent, k) for k in "xyz"],
                       "max": [getattr(center + extent, k) for k in "xyz"]}}
