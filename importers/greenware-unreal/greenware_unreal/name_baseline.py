"""Recover a placed assembly's names, and check an optional older bundle against that placement."""
import json
from pathlib import Path

import unreal

from . import gameplay
from .greenware_glb import read_glb
from .greenware_name_contract import name_contract
from .importer import ROLE_TAG, SOCKET_TAG, to_unreal


def _meshes(actor, resource):
    folder = resource.get_path_name().split(".", 1)[0].rsplit("/", 1)[0]
    return {comp.static_mesh.get_name(): comp.static_mesh
            for comp in actor.get_components_by_class(unreal.StaticMeshComponent)
            if comp.static_mesh and comp.static_mesh.get_path_name().rsplit("/", 1)[0] == folder}


def _tracked_bindings(actor, meshes):
    sockets = {str(socket.socket_name).removeprefix("socket_"): node
               for node, mesh in meshes.items() for socket in mesh.get_sockets_by_tag(SOCKET_TAG)}
    joints = {node.get_name(): node.get_attach_parent().get_name()
              for node in actor.get_components_by_class(unreal.SceneComponent)
              if any(str(tag).startswith("greenware_joint:") for tag in node.component_tags)}
    return sockets, joints


def _collider_names(actor, meshes):
    names = set()
    for mesh in meshes.values():
        body = mesh.get_editor_property("body_setup")
        if body is None:
            continue
        native = body.get_editor_property("agg_geom")
        names.update(str(shape.get_editor_property("name")).removeprefix(gameplay.PREFIX)
                     for field in gameplay.KINDS[:3] for shape in native.get_editor_property(field)
                     if gameplay._ours(shape))
    names.update(str(tag).removeprefix(gameplay.COMPONENT_TAG)
                 for component in actor.get_components_by_class(unreal.ShapeComponent) for tag in component.component_tags
                 if str(tag).startswith(gameplay.COMPONENT_TAG))
    return names


def _render_mesh(asset, index):
    mesh = unreal.DynamicMesh()
    read = unreal.GeometryScriptMeshReadLOD()
    read.lod_type = unreal.GeometryScriptLODType.RENDER_DATA
    read.lod_index = index
    opts = unreal.GeometryScriptCopyMeshFromAssetOptions()
    unreal.GeometryScript_AssetUtils.copy_mesh_from_static_mesh_v2(asset, mesh, opts, read)
    return mesh


def _faces(asset, index, *, positions):
    mesh = _render_mesh(asset, index)
    q = unreal.GeometryScript_MeshQueries
    slots = asset.static_materials
    if mesh.get_triangle_count() != asset.get_num_triangles(index):
        raise ValueError(f"Unreal could not read render triangles on mesh {asset.get_name()!r}")
    for face in range(q.get_num_triangle_i_ds(mesh)):
        material = unreal.GeometryScript_Materials.get_triangle_material_id(mesh, face)
        slot_id = next((i for i in material if type(i) is int), -1)
        if not 0 <= slot_id < len(slots):
            raise ValueError(f"Unreal could not read a material binding on mesh {asset.get_name()!r}")
        slot = slots[slot_id]
        if positions:
            vectors = q.get_triangle_positions(mesh, face)
            triangle = tuple(sorted((v.x, v.y, v.z) for v in vectors if isinstance(v, unreal.Vector)))
            yield str(slot.material_slot_name), triangle
        else:
            yield slot_id


def native_names(actor, resource, proposed):
    """Use the names that older saved Unreal packages actually still expose."""
    meshes = _meshes(actor, resource)
    sockets, joints = _tracked_bindings(actor, meshes)
    roles = set()
    complete_roles = True
    for mesh in meshes.values():
        active = {slot for i in range(mesh.get_num_lods()) for slot in _faces(mesh, i, positions=False)}
        for i in active:
            slot = mesh.static_materials[i]
            material = slot.material_interface
            tag = unreal.EditorAssetLibrary.get_metadata_tag(material, ROLE_TAG) if material else ""
            if tag:
                roles.add(tag)
            else:
                complete_roles = False
    known_roles = dict.fromkeys(roles)
    if not complete_roles:
        known_roles = {**proposed["material_role"], **known_roles}
    return {**proposed, "attachment": dict.fromkeys(sockets), "joint": dict.fromkeys(joints),
            "material_role": known_roles, "collider": dict.fromkeys(_collider_names(actor, meshes))}


def _bundle_faces(glb, index):
    for primitive in glb.primitives(index):
        points = [to_unreal(point) for point in primitive["POSITION"]]
        vertices = [(v.x, v.y, v.z) for v in points]
        corners = primitive["indices"]
        for start in range(0, len(corners), 3):
            yield primitive["material"], tuple(sorted(vertices[i] for i in corners[start:start + 3]))


def _same_faces(actual, expected):
    if len(actual) != len(expected):
        return False
    for (name, triangle), (expected_name, expected_triangle) in zip(sorted(actual), sorted(expected)):
        if name != expected_name or len(triangle) != 3:
            return False
        if any(abs(x - y) > .01 for vertex, other in zip(triangle, expected_triangle) for x, y in zip(vertex, other)):
            return False
    return True


def verified_original(actor, resource, folder, sidecar, recorded_fingerprint):
    """Match the verified snapshot to native geometry and bindings. The snapshot supplies authoring group names."""
    base = Path(folder)
    originals = list(base.glob("*.gw.json"))
    if len(originals) != 1:
        raise ValueError("Give the original Greenware bundle for this placement")
    earlier = json.loads(originals[0].read_bytes())
    if (earlier["asset"] != sidecar["asset"]
            or (recorded_fingerprint and recorded_fingerprint != earlier["fingerprint"])):
        raise ValueError("The original bundle's asset or fingerprint differs from the placement")
    meshes = _meshes(actor, resource)
    sockets, joints = _tracked_bindings(actor, meshes)
    want_sockets = {row["name"]: row["parent"] for row in earlier.get("attachments", [])}
    want_joints = {row["node"]: row["parent"] for row in earlier.get("joints", [])}
    if (sockets, joints) != (want_sockets, want_joints):
        raise ValueError("The original bundle's attachment or joint bindings differ from the placement")
    expected = {}
    for index, level in enumerate(earlier["levels"]):
        glb = read_glb((base / level["file"]).read_bytes())
        for node in glb.nodes():
            if node["mesh"] is not None:
                expected.setdefault(node["name"], []).append((index, glb, node["mesh"]))
    if meshes.keys() != expected.keys():
        raise ValueError("The original bundle's mesh nodes differ from the placement")
    for name, rows in expected.items():
        mesh = meshes[name]
        if mesh.get_num_lods() != len(rows) or any(
            not _same_faces(list(_faces(mesh, index, positions=True)), list(_bundle_faces(glb, submesh)))
            for index, glb, submesh in rows
        ):
            raise ValueError(f"The original bundle's geometry or material bindings differ on mesh {name!r}")
    contract = name_contract(earlier)
    if _collider_names(actor, meshes) != contract["collider"].keys():
        raise ValueError("The original bundle's collider names differ from the placement")
    return contract
