"""Hand sockets and kinematic collision on native Unreal skeletal assets."""
import hashlib
import json
import struct
from pathlib import Path
from uuid import uuid4

import unreal

from . import gameplay

SOCKETS_TAG = "GreenwareBoneSockets"
PHYSICS_TAG = "GreenwareCharacterPhysics"


def interchange_source(path, glb, attachments, original):
    """Interchange promotes joint children to bones. Import its skin without the socket empties, found by name: they
    are not always the last nodes (a swap slot's node comes after them, M1-51)."""
    if not attachments:
        return _cached_glb(path, glb.json, glb.bin, original)
    doc = glb.json.copy()
    nodes = doc["nodes"]
    names = {a["node"] for a in attachments}
    gone = [i for i, n in enumerate(nodes) if n.get("name") in names]
    joints = {j for skin in doc.get("skins", []) for j in skin["joints"]}
    if (len(gone) != len(names) or any(nodes[i].get("children") or "mesh" in nodes[i] for i in gone)
            or joints & set(gone)):
        raise ValueError(f"expected each attachment point's node ({', '.join(sorted(names))}) to be an empty leaf "
                         "outside the skin: build the bundle again with this version of Greenware")
    keep = [i for i in range(len(nodes)) if i not in set(gone)]
    new = {old: k for k, old in enumerate(keep)}
    doc["nodes"] = []
    for i in keep:
        entry = nodes[i].copy()
        if "children" in entry:
            entry["children"] = [new[c] for c in entry["children"] if c in new]
            if not entry["children"]:
                del entry["children"]
        doc["nodes"].append(entry)
    doc["skins"] = [{**skin, "joints": [new[j] for j in skin["joints"]],
                     **({"skeleton": new[skin["skeleton"]]} if "skeleton" in skin else {})}
                    for skin in doc.get("skins", [])]
    doc["scenes"] = [{**sc, "nodes": [new[n] for n in sc.get("nodes", []) if n in new]} for sc in doc.get("scenes", [])]
    if doc.get("animations"):
        doc["animations"] = [{**anim, "channels": [{**c, "target": {**c["target"], "node": new[c["target"]["node"]]}}
                                                   for c in anim["channels"] if c["target"].get("node") in new]}
                             for anim in doc["animations"]]
    return _cached_glb(path, doc, glb.bin)


def level_source(path, glb, slot):
    """Give Interchange just the mesh being added to this character component.
    Keep the skin indices and bind matrices. The existing animation stays on the full rig."""
    doc = glb.json.copy()
    nodes = doc["nodes"]
    selected = nodes[0] if slot is None else next((n for n in nodes[1:] if n["name"] == slot), {})
    if "mesh" not in selected:
        raise ValueError(f"{path.name} needs a skinned mesh for {slot or 'the body'} in Unreal. "
                         "Keep one part of it at all distances.")
    joints = doc["skins"][0]["joints"]
    if joints != list(range(1, len(joints) + 1)):
        raise ValueError("Unexpected joint order in the far level. Rebuild the character.")
    doc["nodes"] = [{**nodes[0], "mesh": 0}, *[nodes[j] for j in joints]]
    doc["meshes"] = [doc["meshes"][selected["mesh"]]]
    doc["scenes"] = [{**s, "nodes": [0]} for s in doc["scenes"]]
    doc.pop("animations", None)
    return _cached_glb(path, doc, glb.bin)


def _cached_glb(path, doc, binary, original=None):
    # UE 5.9's GLTF reader calls AsString on every value in asset.extras. Keep the
    # checked link structured for Greenware and give only Interchange JSON text.
    asset = doc.get("asset", {})
    extras = asset.get("extras", {})
    link = extras.get("greenware") if isinstance(extras, dict) else None
    if isinstance(link, dict):
        text = json.dumps(link, separators=(",", ":"))
        doc = {**doc, "asset": {**asset, "extras": {**extras, "greenware": text}}}
    elif original is not None:
        return _cached_bytes(path, original)

    raw = json.dumps(doc, separators=(",", ":")).encode()
    raw += b" " * (-len(raw) % 4)
    if original is None:
        tail = (struct.pack("<I4s", len(binary), b"BIN\0"), binary)
    else:
        # Preserve all following chunks, including extension data, byte for byte.
        size, kind = struct.unpack_from("<I4s", original, 12)
        if kind != b"JSON":
            raise ValueError(f"Expected a JSON first chunk in {path.name}")
        tail = (memoryview(original)[20 + size:],)
    total = 20 + len(raw) + sum(map(len, tail))
    header = struct.pack("<4sIII4s", b"glTF", 2, total, len(raw), b"JSON")
    return _cached_bytes(path, b"".join((header, raw, *tail)))


def _cached_bytes(path, data):
    """Give Interchange the checked input even if the author has since replaced the bundle or cache."""
    cache = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_intermediate_dir()))
    output = cache / "Greenware" / hashlib.sha256(data).hexdigest() / path.name
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.is_symlink() or not output.is_file() or output.read_bytes() != data:
        tmp = output.with_suffix("." + uuid4().hex)
        tmp.write_bytes(data)
        tmp.replace(output)
    return output


def _rest(mesh, bones):
    lib = unreal.AnimPoseExtensions
    pose = lib.get_reference_pose(mesh.get_editor_property("skeleton"))
    return {b: lib.get_ref_bone_pose(pose, b, unreal.AnimPoseSpaces.WORLD) for b in bones}


def _sockets(mesh, glb, attachments, rest):
    from .importer import to_unreal, to_unreal_rotation

    library = unreal.EditorAssetLibrary
    old = set(json.loads(library.get_metadata_tag(mesh, SOCKETS_TAG) or "[]"))
    wanted = {a["node"]: a["parent"] for a in attachments}
    for name in wanted:
        if mesh.find_socket(name) and name not in old:
            raise ValueError(f"{mesh.get_name()} already has a project socket named {name}")
    for name in old:
        sock = mesh.find_socket(name)
        if sock and str(sock.get_editor_property("bone_name")) != wanted.get(name):
            if not mesh.remove_socket(name):
                raise ValueError(f"could not remove skeletal socket {name}")
    frames = []
    for n in glb.nodes():
        local = unreal.Transform(location=to_unreal(n["translation"]), rotation=to_unreal_rotation(n["rotation"]))
        world = unreal.MathLibrary.compose_transforms(local, frames[n["parent"]]) if n["parent"] is not None else local
        frames.append(world)
        name = n["name"]
        if name in wanted:
            bone = wanted[name]
            relative = unreal.MathLibrary.make_relative_transform(world, rest[bone])
            sock = mesh.find_socket(name)
            if not sock:
                sock = unreal.get_default_object(unreal.SkeletalMeshToolset).call_method("AddSocket", args=(mesh, name, bone))
            sock.set_editor_property("relative_location", relative.translation)
            sock.set_editor_property("relative_rotation", relative.rotation.rotator())
    library.set_metadata_tag(mesh, SOCKETS_TAG, json.dumps(sorted(wanted)))


def _body_setups(physics):
    return {str(b.get_editor_property("bone_name")): b for b in unreal.ObjectIterator(unreal.BodySetup)
            if b.get_outer() == physics}


def _collision(mesh, shapes, rest):
    library = unreal.EditorAssetLibrary
    tools = unreal.get_default_object(unreal.PhysicsAssetToolset)
    source = mesh.get_editor_property("physics_asset")
    path = mesh.get_path_name().split(".")[0] + "_GreenwarePhysics"
    fresh = not library.does_asset_exist(path)
    if fresh:
        if not source:
            source = tools.call_method("CreateFromMesh", args=(mesh.get_path_name(), False))
        physics = library.duplicate_loaded_asset(source, path)
        if not physics:
            raise ValueError("could not create the character physics asset")
        library.set_metadata_tag(physics, PHYSICS_TAG, "1")
    else:
        physics = library.load_asset(path)
        if not isinstance(physics, unreal.PhysicsAsset) or library.get_metadata_tag(physics, PHYSICS_TAG) != "1":
            raise ValueError(f"{path} already belongs to the project")
    required = {s["bone"] for s in shapes}
    existing = set(tools.call_method("GetBodyNames", args=(physics,)))
    if fresh:
        for bone in existing - required:
            tools.call_method("RemoveBody", args=(physics, bone))
    for bone in required - existing:
        tools.call_method("AddBody", args=(physics, bone))
    bodies = _body_setups(physics)
    for bone in required | (existing & set(bodies)):
        if fresh and bone not in required:
            continue
        body = bodies[bone]
        agg = body.get_editor_property("agg_geom")
        for field in gameplay.KINDS:
            kept = [] if fresh else [e for e in agg.get_editor_property(field) if not gameplay._ours(e)]
            agg.set_editor_property(field, kept)
        body.set_editor_property("agg_geom", agg)
    for s in shapes:
        bone, group = s["bone"], gameplay.PREFIX + s["group"]
        xf = rest[bone]
        kind = s["shape"]
        if kind == "hull":
            local_points = [xf.inverse_transform_location(gameplay.to_unreal_point(p)) for p in s["points"]]
            local = {"points": [[v.x / 100, -v.y / 100, v.z / 100] for v in local_points]}
            holder = unreal.StaticMesh()
            holder.set_editor_property("body_setup", unreal.BodySetup(outer=holder))
            gameplay.GS.set_simple_collision_of_static_mesh(gameplay._hull(local), holder,
                                                           unreal.GeometryScriptSetSimpleCollisionOptions())
            elem, = holder.get_editor_property("body_setup").get_editor_property("agg_geom").get_editor_property("convex_elems")
            elem.set_editor_property("name", group)
            body = bodies[bone]
            agg = body.get_editor_property("agg_geom")
            agg.set_editor_property("convex_elems", [*agg.get_editor_property("convex_elems"), elem])
            body.set_editor_property("agg_geom", agg)
        else:
            elem = gameplay._box(s) if kind == "box" else gameplay._capsule(s)
            world = unreal.Transform(location=elem.get_editor_property("center"), rotation=elem.get_editor_property("rotation"))
            local = unreal.MathLibrary.make_relative_transform(world, xf)
            args = (physics, bone, group, local.translation, local.rotation.rotator())
            if kind == "box":
                tools.call_method("SetBox", args=(*args, *(100 * v for v in s["size"])))
            else:
                tools.call_method("SetCapsule", args=(*args, 100 * s["radius"], 100 * s["length"]))
    mesh.set_editor_property("physics_asset", physics)
    library.save_loaded_asset(physics)


def apply(mesh, glb, side):
    points = side.get("attachments", [])
    shapes = side.get("gameplay", {}).get("collision", [])
    bones = {s["parent"] for s in points} | {s["bone"] for s in shapes}
    rest = _rest(mesh, bones)
    if points or unreal.EditorAssetLibrary.get_metadata_tag(mesh, SOCKETS_TAG):
        _sockets(mesh, glb, points, rest)
    physics = mesh.get_editor_property("physics_asset")
    if shapes or (physics and unreal.EditorAssetLibrary.get_metadata_tag(physics, PHYSICS_TAG)):
        _collision(mesh, shapes, rest)
