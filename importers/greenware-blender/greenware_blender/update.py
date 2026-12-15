"""Replace authored geometry on one placed Blender asset, retaining its native object and mesh IDs."""
from __future__ import annotations

from array import array
import json
from math import isclose
from pathlib import Path
import re

import bpy
from mathutils import Vector

from .greenware_name_contract import compare_names, name_change_note, name_contract
from .mesh_data import BASELINE, Geometry
from .collider_update import ColliderChanges
from .transaction import DataSnapshot, import_bundle


def _placement(context):
    active = context.active_object
    if context.mode != "OBJECT" or active is None or active not in context.selected_objects:
        raise ValueError("Select an object on the placed Greenware asset in Object Mode")
    placements = set()
    for selected in context.selected_objects:
        owners = set()
        obj = selected
        while obj is not None:
            owners.update(c for c in obj.users_collection if "greenware_sidecar" in c)
            obj = obj.parent
        if len(owners) != 1:
            raise ValueError(f"{selected.name}: select objects belonging to one Greenware placement")
        placements.update(owners)
    if len(placements) != 1:
        raise ValueError("The selection spans more than one Greenware placement")
    coll = placements.pop()
    # A collection can occur in several scenes, in two branches of one scene, or under an instanced parent.
    path = set()
    current = coll
    containers = [*bpy.data.collections, *(s.collection for s in bpy.data.scenes)]
    while current != context.scene.collection:
        parents = [c for c in containers if current in c.children[:]]
        if len(parents) != 1 or current in path or current.library or current.override_library:
            raise ValueError(f"{coll.name}: the collection is shared, linked or outside the current scene")
        path.add(current)
        current = parents[0]
    if any(o.instance_collection in path for o in bpy.data.objects):
        raise ValueError(f"{coll.name}: updating an instanced collection would affect other placements")
    return coll


def _parents(side):
    """All imported nodes at each level. An attachment empty exists only at the near level."""
    root = side["asset"]
    result = {}
    for level in range(len(side["levels"])):
        result[level, root] = None
        pieces = [{"node": d["node"], "parent": root} for d in side.get("gameplay", {}).get("damage", [])]
        entries = [*side.get("joints", []), *pieces, *(side.get("attachments", []) if level == 0 else [])]
        for row in entries:
            key = (level, row["node"])
            if key in result:
                raise ValueError(f"Ambiguous Greenware node {key}")
            result[key] = (level, row["parent"])
    return result


def _rows(side):
    return [row for field in ("joints", "attachments") for row in side.get(field, [])]


def _rig(side, keyed):
    """The joints and attachment points, each with its part's key. A part's number follows the order parts are
    declared in, which a revision may change, so it is left out. When the placement is older than keys, the part's group stands in for its key."""
    groups = {p["id"]: p["group"] for p in side["parts"]}
    identities = set()
    for row in side.get("joints", []):
        identity = (groups[row["part"]], row["parent"], row["kind"], tuple(row["axis"]),
                    tuple(row["limits"]), tuple(row["pivot"]))
        if identity in identities:
            raise ValueError("Two moving parts have the same group and joint frame and cannot be matched safely")
        identities.add(identity)
    def told(field, also=()):
        rows = [{**{k: v for k, v in row.items() if k not in ("part", "key", *also)},
                 "on": row["key"] if keyed else groups[row["part"]]} for row in side.get(field, [])]
        return sorted(rows, key=lambda row: row["node"])

    return told("joints"), told("attachments", ("position",))


def _legacy_key(obj, side):
    if "greenware_level" in obj:
        return (obj["greenware_level"], side["asset"])
    if "greenware_attachment" in obj:
        attachment = obj["greenware_attachment"]
        matches = [(0, a["node"]) for a in side.get("attachments", []) if a["name"] == attachment.get("name")]
    elif "greenware_joint" in obj:
        matches = []
        for row in side.get("joints", []):
            name = row["node"]
            for level in range(len(side["levels"])):
                label = name + (f"_L{level}" if level else "")
                if re.fullmatch(re.escape(label) + r"(?:\.\d{3,})?", obj.name):
                    matches.append((level, name))
    else:
        return None  # A project object may live alongside the imported nodes.
    if len(matches) != 1:
        raise ValueError(f"{obj.name}: cannot identify this legacy Greenware node")
    return matches[0]


def _placed_nodes(coll, side, parents):
    result = {}
    for obj in coll.objects:
        if "greenware_node" in obj:
            key = (obj.get("greenware_node_level"), obj["greenware_node"])
        else:
            key = _legacy_key(obj, side)
        if key is None:
            continue
        if key not in parents or key in result:
            raise ValueError(f"{obj.name}: ambiguous or unexpected node in the Greenware placement")
        result[key] = obj
    if result.keys() != parents.keys():
        raise ValueError(f"{coll.name}: the installed nodes differ from its recorded hierarchy")
    for key, obj in result.items():
        parent = parents[key]
        if parent is None:
            wrong_parent = obj.parent in result.values()
        else:
            wrong_parent = parent not in result or obj.parent != result[parent]
        if wrong_parent:
            raise ValueError(f"{obj.name}: the installed parent differs from the bundle")
    return result


def _uv_settings(mesh):
    return {key: next((layer.name for layer in mesh.uv_layers if getattr(layer, key)), None)
            for key in ("active", "active_render", "active_clone")}


def _restore_uv_settings(mesh, settings):
    for key, name in settings.items():
        if name and name in mesh.uv_layers:
            setattr(mesh.uv_layers[name], key, True)


def _write_mesh(target, donor, uv_settings):
    donor.apply(target)
    _restore_uv_settings(target, uv_settings)


def _roles(mesh):
    roles = list(mesh.get("greenware_roles", []))
    if (not all(isinstance(role, str) for role in roles)
            or len(roles) != len(mesh.materials) or len(set(roles)) != len(roles)):
        raise ValueError(f"{mesh.name}: material slots do not match its recorded Greenware roles")
    return roles


def _part_bindings(geometry, roles, side):
    """Check role assignments when the sidecar and the part-value UV identify one role per face."""
    part = side.get("values", {}).get("part", {})
    layer = geometry.attributes.get(f"UV{part.get('set')}")
    if not layer or part.get("channel") not in ("x", "y"):
        return None
    bindings = {p["id"]: p.get("slot", p.get("material")) for p in side.get("parts", [])}
    channel = ("x", "y").index(part["channel"])
    uv = layer[2]
    slots = geometry.attributes.get("material_index")
    consistent = True
    for face, start in enumerate(geometry.loop_starts):
        # The importer produces triangles. Mixed or unknown IDs cannot establish original paint.
        end = geometry.loop_starts[face + 1] if face + 1 < len(geometry.loop_starts) else geometry.counts[2]
        if end - start != 3:
            return None
        corners = uv[2 * start + channel:2 * (start + 3) + channel:2]
        role = bindings.get(corners[0]) if len(corners) == 3 and corners[0] == corners[1] == corners[2] else None
        if role not in roles:
            return None
        slot = slots[2][face] if slots else 0
        if slot >= len(roles) or slot < 0 or roles[slot] != role:
            consistent = False
    return consistent


def _mesh_plan(obj, donor, mesh_owners, old, new, *, skinned=False):
    mesh = obj.data
    if (mesh.library or mesh.override_library or mesh.is_editmode or mesh.shape_keys or (obj.vertex_groups and not skinned)
            or mesh_owners.get(mesh, 0) != 1 or mesh.skin_vertices):
        raise ValueError(f"{obj.name}: updating a linked, edited, shared, weighted or shape-key mesh is unsafe")
    old_roles, new_roles = _roles(mesh), _roles(donor)
    if set(old_roles) != set(new_roles):
        raise ValueError(f"{obj.name}: the revised material roles differ from the installed slots")
    # UV0 is texture space. The installed sidecar identifies every value set its writer emitted.
    # A new donor set may have the same name as a UV map or a generic attribute the artist added.
    authored_uvs = {"UV0", *(f"UV{value['set']}" for value in old.get("values", {}).values())}
    installed_uvs = set(mesh.uv_layers.keys())
    for name in mesh.attributes.keys():
        if re.fullmatch(r"UV[0-4]", name) and (name not in authored_uvs or name not in installed_uvs):
            raise ValueError(f"{obj.name}: cannot replace project mesh attribute {name!r}")
        if name == "greenware_wind" and "kind" not in old.get("values", {}):
            raise ValueError(f"{obj.name}: cannot replace project mesh attribute {name!r}")
    removed_uvs = installed_uvs - set(donor.uv_layers.keys())
    if removed_uvs:
        raise ValueError(f"{obj.name}: the revision would remove installed UV layers {sorted(removed_uvs)}")
    before, after = Geometry.read(mesh), Geometry.read(donor)
    if old_roles != new_roles:
        # Retain the installed slot order, including DATA and OBJECT assignments. Translate every donor face.
        indices = [old_roles.index(role) for role in new_roles]
        kind, domain, values = after.attributes["material_index"]
        after.attributes["material_index"] = (kind, domain, array("i", (indices[i] for i in values)))
    if before != after and any(child.parent_type.startswith("VERTEX") for child in obj.children):
        raise ValueError(f"{obj.name}: a project child depends on specific mesh vertices")
    if (before != after and len(old_roles) > 1 and _part_bindings(after, old_roles, new) is True
            and _part_bindings(before, old_roles, old) is False):
        raise ValueError(f"{obj.name}: installed face materials differ from their recorded part roles")
    return mesh, before, after, _uv_settings(mesh)


def _basis(obj):
    return [float(v) for row in obj.matrix_basis for v in row]


def _same_frame(installed, donor):
    previous = installed.get("greenware_rest_basis", _basis(installed))
    revised = donor["greenware_rest_basis"]
    return len(previous) == len(revised) == 16 and all(
        isclose(a, b, abs_tol=1e-6, rel_tol=0) for a, b in zip(previous, revised))


def _original_nodes(sidecar, old, staged, new, installed, parents):
    """Resolve evidence for the first update of a file saved before baselines were recorded."""
    if all(BASELINE in obj for obj in installed.values() if obj.type == "MESH"):
        return {}
    if sidecar is None:
        if old == new:
            return _placed_nodes(staged, old, parents)
        raise ValueError("This older placement needs its original .gw.json in the Original bundle field "
                         "to verify that its geometry has not been edited")
    if not sidecar.is_file() or sidecar.name != f"{old['asset']}.gw.json":
        raise ValueError("Select the original installed revision's .gw.json in the Original bundle field")
    original = import_bundle(sidecar.parent)
    if json.loads(original["greenware_sidecar"]) != old:
        raise ValueError("The original bundle differs from the revision recorded in this placement")
    return _placed_nodes(original, old, parents)


def _prepare(coll, staged, old, original_sidecar):
    new_text = staged["greenware_sidecar"]
    new = json.loads(new_text)
    if old["asset"] != new["asset"]:
        raise ValueError(f"Select the {old['asset']!r} bundle for this placement. The revision is for {new['asset']!r}")
    if old.get("skeleton") or new.get("skeleton"):  # before any other check, so a slotted figure is refused for this
        raise ValueError("For a skinned asset (its armature, weights, clip"
                         + (" and swap slots" if old.get("slots") or new.get("slots") else "")
                         + "), save the scene and run greenware update with --engine blender, --original and "
                         "--preview. Without the original, import the revision as a new asset")
    keyed = all("key" in row for row in _rows(old) + _rows(new))
    if _rig(old, keyed) != _rig(new, keyed):
        raise ValueError("Joint or attachment identities, parents or joint frames changed. Restore the original "
                         "names, parents and joint frames, or import the revision as a new placement. A part added before "
                         "one that moves or holds an attachment point, in the same group, needs a key= of its own")
    parents = _parents(old)
    if parents != _parents(new) or old.get("frame") != new.get("frame"):
        raise ValueError("The revised levels, hierarchy or asset frame differ from the placement")
    if old.get("materials") != new.get("materials"):
        old_roles = {k: (v.get("role", k), bool(v.get("two_sided", False))) for k, v in old.get("materials", {}).items()}
        new_roles = {k: (v.get("role", k), bool(v.get("two_sided", False))) for k, v in new.get("materials", {}).items()}
        if old_roles != new_roles:
            raise ValueError("The revised material roles or sidedness differ from the placement")
        raise ValueError("The revised authored material properties or textures differ from the placement, and Update "
                         "placed asset does not replace materials yet; import the revision as a new asset")
    def other_gameplay(side):
        game = {k: v for k, v in side.get("gameplay", {}).items() if k != "collision"}
        if "damage" in game:
            game["damage"] = [{k: d[k] for k in ("name", "node", "groups")} for d in game["damage"]]
        return game
    if other_gameplay(old) != other_gameplay(new):
        raise ValueError("The revised gameplay properties differ. Restore the original mass, surfaces and project "
                         "data, or import the revision as a new placement")
    installed = _placed_nodes(coll, old, parents)
    incoming = _placed_nodes(staged, new, parents)
    originals = _original_nodes(original_sidecar, old, staged, new, installed, parents)
    mesh_owners = {}
    for obj in bpy.data.objects:
        if obj.type == "MESH":
            mesh_owners[obj.data] = mesh_owners.get(obj.data, 0) + 1
    plans, properties, moves = [], [], []
    old_points = {row["node"]: row["position"] for row in old.get("attachments", [])}
    new_points = {row["node"]: row["position"] for row in new.get("attachments", [])}
    for key, obj in installed.items():
        donor = incoming[key]
        if obj.type != donor.type or obj.library or obj.override_library:
            raise ValueError(f"{obj.name}: the revised node type differs or the placed object is linked")
        if len(obj.users_collection) != 1:
            raise ValueError(f"{obj.name}: the installed object is also linked to another collection")
        if parents[key] is not None and not _same_frame(obj, donor):
            previous = obj.get("greenware_rest_basis")
            revised = list(donor["greenware_rest_basis"])
            if previous is None and key in originals:
                previous = _basis(originals[key])
            if (key[1] not in old_points or old_points[key[1]] == new_points[key[1]]
                    or previous is None or len(previous) != 16
                    or any(not isclose(previous[i], revised[i], abs_tol=1e-6, rel_tol=0)
                           for i in range(16) if i not in (3, 7, 11))):
                raise ValueError(f"{obj.name}: cannot verify the same joint or attachment orientation. "
                                 "Restore the original frame or import as a new placement")
            # Add the authored translation in the parent frame. Keep project offsets, orientation,
            # the socket object itself and each child's native parent and local transform.
            before = obj.location.copy()
            parent_delta = Vector(tuple(revised[i] - previous[i] for i in (3, 7, 11)))
            try:
                local_delta = obj.matrix_parent_inverse.to_3x3().inverted() @ parent_delta
            except ValueError as exc:
                raise ValueError(f"{obj.name}: restore an invertible parent transform before moving this socket") from exc
            moves.append((obj, before, before + local_delta, parent_delta))
            if "greenware_node" in obj:
                properties.append((obj, "greenware_rest_basis", revised))
        if obj.type == "MESH":
            plan = _mesh_plan(obj, donor.data, mesh_owners, old, new)
            expected = obj.get(BASELINE)
            if expected is None:
                expected = originals[key].get(BASELINE)
            if not expected or plan[1].digest() != expected:
                raise ValueError(f"{obj.name}: its geometry differs from the original placement; "
                                 "updating would discard edits made in Blender")
            revised_digest = plan[2].digest()
            if obj.get(BASELINE) != revised_digest:
                properties.append((obj, BASELINE, revised_digest))
            if plan[1] != plan[2]:
                plans.append(plan)
        # Record legacy identities after the first successful revision. Future edits can use display names or poses.
        if "greenware_node" not in obj:
            for field in ("greenware_node", "greenware_node_level", "greenware_rest_basis"):
                value = donor[field]
                properties.append((obj, field, value.to_list() if hasattr(value, "to_list") else value))
        if "greenware_attachment" in donor:  # its part's number follows the revision's order
            mark, held = donor["greenware_attachment"].to_dict(), obj.get("greenware_attachment")
            if held is not None and held.to_dict() != mark:
                properties.append((obj, "greenware_attachment", mark))
        if "greenware_switch_m" in donor:
            switch = list(donor["greenware_switch_m"])
            if list(obj.get("greenware_switch_m", [])) != switch:
                properties.append((obj, "greenware_switch_m", switch))
    collisions = ColliderChanges(coll, old, new, staged, installed, incoming)
    return plans, properties, moves, collisions, new_text


def update_placed_asset(context, bundle_dir, original_sidecar=None, *, changes=None):
    """Apply a compatible bundle to the selected placement. No save, selection change or new placement."""
    coll = _placement(context)
    old_text = coll["greenware_sidecar"]
    old = json.loads(old_text)
    if any(Path(bundle_dir).glob("*.scene.gw.json")):
        raise ValueError(f"To update {old['asset']}, select its own bundle inside the scene's assets folder. "
                         "Use File > Import for a new scene.")
    before_stage = DataSnapshot()
    try:
        staged = import_bundle(bundle_dir)
        try:
            plans, properties, moves, collisions, new_text = _prepare(coll, staged, old, original_sidecar)
        except ValueError as exc:
            proposed = json.loads(staged["greenware_sidecar"])
            if old["asset"] == proposed["asset"]:
                note = name_change_note(compare_names(name_contract(old), name_contract(proposed)))
                if note:
                    raise ValueError(str(exc) + note) from exc
            raise
    finally:
        before_stage.discard_new()

    touched, changed, translated = [], [], []
    before_apply = DataSnapshot()
    try:
        for mesh, previous, revised, uv_settings in plans:
            touched.append((mesh, previous, uv_settings))  # include a write that throws partway through
            _write_mesh(mesh, revised, uv_settings)
        for obj, before, after, _ in moves:
            translated.append((obj, before))
            obj.location = after
        for obj, key, value in properties:
            prior = obj.get(key)
            for plain in ("to_list", "to_dict"):  # Blender's own array or group, as a list or dict to put back
                if hasattr(prior, plain):
                    prior = getattr(prior, plain)()
            changed.append((obj, key, prior))
            obj[key] = value
        collisions.apply(old["asset"])
        coll["greenware_sidecar"] = new_text
        context.view_layer.update()
    except BaseException:
        coll["greenware_sidecar"] = old_text
        collisions.rollback()
        before_apply.discard_new()
        for obj, key, prior in reversed(changed):
            if prior is None:
                if key in obj:
                    del obj[key]
            else:
                obj[key] = prior
        for obj, before in reversed(translated):
            obj.location = before
        for mesh, previous, settings in reversed(touched):
            previous.apply(mesh)
            _restore_uv_settings(mesh, settings)
        context.view_layer.update()
        raise
    collisions.finish()
    if changes is not None:
        changes["attachments"] = {obj["greenware_attachment"]["name"]: list(parent_delta)
                                  for obj, _, _, parent_delta in moves}
        changes["colliders"] = dict(collisions.names)
    return coll
