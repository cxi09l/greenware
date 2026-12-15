"""Revise only mesh geometry in a disposable Blender worker. Never write the original .blend."""
from collections import Counter
import hashlib
import json
from pathlib import Path

import bpy

from .mesh_data import BASELINE
from .rig_weights import plan, weights
from .transaction import DataSnapshot, import_bundle
from .update import _mesh_plan, _write_mesh


def _hash(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, allow_nan=False,
                                     sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _name(obj):
    return obj.name if obj else None


def _constraints(items):
    result = []
    for c in items:
        target = getattr(c, "target", None)
        result.append([c.name, c.type, c.influence, c.mute, _name(target), getattr(c, "subtarget", ""),
                       getattr(c, "chain_count", None), _name(getattr(c, "pole_target", None)),
                       getattr(c, "pole_subtarget", ""), getattr(c, "pole_angle", None)])
    return result


def native_rig_state(obj):
    """Reopen proof includes the actual saved links, timing, artist groups and evaluated controls."""
    row = {"data": _name(obj.data), "constraints": _constraints(obj.constraints)}
    if obj.type == "MESH":
        row["weights"] = _hash(weights(obj))
        row["groups"] = [[g.name, g.lock_weight] for g in obj.vertex_groups]
        row["modifiers"] = [[m.name, m.type, _name(getattr(m, "object", None))] for m in obj.modifiers]
    if obj.type == "ARMATURE":
        row["bones"] = {b.name: [_name(b.parent), _constraints(b.constraints),
                                 [round(v, 5) for r in b.matrix for v in r]] for b in obj.pose.bones}
        if a := obj.animation_data:
            row["action"] = [_name(a.action), a.action_blend_type, a.action_extrapolation, a.action_influence,
                             a.use_nla, getattr(a, "action_slot_handle", None)]
            row["tracks"] = [[t.name, t.mute, t.is_solo, [[s.name, s.type, _name(s.action), s.frame_start,
                              s.frame_end, s.action_frame_start, s.action_frame_end, s.scale, s.repeat,
                              s.influence, s.mute, getattr(s, "action_slot_handle", None)] for s in t.strips]]
                             for t in a.nla_tracks]
    return row


def _parts(folder, side):
    inventory = side.get("files")
    if not inventory:
        raise ValueError("A skinned revision requires the original bundle with its file inventory")
    name = side["asset"] + ".parts.json"
    record = (folder / name).read_bytes()
    if hashlib.sha256(record).hexdigest() != json.loads((folder / inventory).read_bytes())["files"].get(name):
        raise ValueError("The parts record differs from its file inventory")
    return {p["id"]: p for p in json.loads(record)["parts"]}


def _check(old, new):
    if not old.get("skeleton") or not new.get("skeleton"):
        raise ValueError("A saved rig needs bones in both bundles")
    for field in ("asset", "frame", "materials", "attachments", "gameplay", "behaviours", "joints"):
        if old.get(field) != new.get(field):
            raise ValueError(f"Keep {field} unchanged for a geometry revision of this saved rig")
    for field in ("bones", "clip"):
        if old["skeleton"][field] != new["skeleton"][field]:
            raise ValueError(f"Keep the original {field} to preserve the artist's actions and controls")
    if len(old["levels"]) != len(new["levels"]):
        raise ValueError("Keep the same number of far levels for this placed character")


def _nodes(coll):
    result = {}
    for obj in coll.objects:
        if "greenware_node" not in obj:
            continue
        key = obj["greenware_node_level"], obj["greenware_node"]
        if key in result:
            raise ValueError(f"Two placed objects have the same authored identity {key}")
        result[key] = obj
    return result


def _prepare(coll, old, req):
    source, folder = Path(req["original"]).parent, Path(req["bundle"])
    before = DataSnapshot()
    plans = []
    try:
        original = import_bundle(source, geometry_only=True)
        if json.loads(original["greenware_sidecar"]) != old:
            raise ValueError("Give the original bundle that was installed in this exact placement")
        incoming = import_bundle(folder, geometry_only=True)
        text = incoming["greenware_sidecar"]
        new = json.loads(text)
        _check(old, new)
        if original.get("greenware_motion_hash") != incoming.get("greenware_motion_hash"):
            raise ValueError("Animation keys changed. Import a new rig to inspect the new Actions, "
                             "or keep the original motion for a geometry-only update.")
        if new["fingerprint"] != req["fingerprint"]:
            raise ValueError("The revision changed while loading the saved rig")
        parts = _parts(source, old), _parts(folder, new)
        installed, first, last = _nodes(coll), _nodes(original), _nodes(incoming)
        if installed.keys() != first.keys() or first.keys() != last.keys():
            raise ValueError("Keep the same body, slots, attachment names and levels in this rig revision")
        arms = [o for o in coll.objects if o.type == "ARMATURE" and "greenware_rig" in o]
        if len(arms) != 1 or arms[0].parent != installed[0, old["asset"]]:
            raise ValueError("The placed meshes must still belong to the original armature")
        arm = arms[0]
        bones = {b["name"] for b in old["skeleton"]["bones"]}
        if not bones <= set(arm.data.bones.keys()):
            raise ValueError("Restore the authored bones in this armature before updating it")
        owners = Counter(o.data for o in bpy.data.objects if o.type == "MESH")
        switches = []
        for key, obj in installed.items():
            donor = last[key]
            if obj.type != donor.type or obj.type != first[key].type or obj.library or obj.override_library:
                raise ValueError(f"{obj.name}: keep each node's type and use local objects")
            if "greenware_switch_m" in donor:
                switches.append((obj, list(donor["greenware_switch_m"])))
            if obj.type != "MESH":
                continue
            if (len(obj.users_collection) != 1 or not any(m.type == "ARMATURE" and m.object == arm for m in obj.modifiers)
                    or obj.get("greenware_slot") != donor.get("greenware_slot")):
                raise ValueError(f"{obj.name}: keep one local placement, its slot and the armature link")
            mesh, prior, after, uv = _mesh_plan(obj, donor.data, owners, old, new, skinned=True)
            if prior.digest() != obj.get(BASELINE, first[key].get(BASELINE)):
                raise ValueError(f"{obj.name}: its geometry was edited in Blender. Preserve that copy separately.")
            paint = weights(obj)
            result, report = plan(prior, after, old, new, parts, paint)
            if report["changed_indices"] and any(
                    m.type == "HOOK" and len(m.vertex_indices) for m in obj.modifiers):
                raise ValueError(f"{obj.name}: a hook uses vertex numbers. Keep the same topology "
                                 "or bind the hook to a painted vertex group first.")
            report.update(level=key[0], node=key[1], painted_before=_hash(paint), painted_after=_hash(result),
                          geometry_before=prior.digest(), geometry_after=after.digest())
            plans.append((obj, after, uv, result, report))
        if not plans:
            raise ValueError("The saved rig has no identified body or garment meshes")
        return plans, switches, arm, text
    finally:
        before.discard_new()


def _replace(obj, geometry, uv, result, report):
    if report["geometry_before"] == report["geometry_after"] and report["painted_before"] == report["painted_after"]:
        return
    # Mesh.clear_geometry also clears the group table on recent Blender versions.
    previous = [(g.name, g.lock_weight) for g in obj.vertex_groups]
    active = obj.vertex_groups.active_index
    _write_mesh(obj.data, geometry, uv)
    groups = {}
    for i, (name, _) in enumerate(previous):
        g = obj.vertex_groups.get(name) or obj.vertex_groups.new(name=name)
        if g.index != i or g.name != name:
            raise ValueError(f"{obj.name}: the original vertex group order could not be restored")
        groups[name] = g
    for v, row in enumerate(result):
        for name, value in row.items():
            groups[name].add([v], value, "REPLACE")
    for name, lock in previous:
        groups[name].lock_weight = lock
    obj.vertex_groups.active_index = active
    if _hash(weights(obj)) != report["painted_after"]:
        raise ValueError(f"{obj.name}: the transfer differs from the proposed weights")
    obj[BASELINE] = geometry.digest()


def revise(coll, old, req):
    folder = Path(req["output_scene"]).parent
    plans, switches, arm, text = _prepare(coll, old, req)
    bpy.context.view_layer.update()
    pose = native_rig_state(arm)
    meshes = {obj.name: report for obj, _, _, _, report in plans}
    exact = sum(r["exact"] for r in meshes.values())
    affected = sum(len(r["affected"]) for r in meshes.values())
    removed = sum(len(r["unmatched_original"]) for r in meshes.values())
    receipt = {"scene_sha256": req["source_hash"], "placement": coll.name, "frame": bpy.context.scene.frame_current,
               "from": old["fingerprint"], "to": req["fingerprint"], "revision": req["generation"],
               "meshes": meshes, "armature": arm.name, "pose": pose}
    token = _hash(receipt)
    approval = req.get("approval")
    if approval is not None and approval != token:
        raise ValueError("The approval is stale. Run update with --preview again and inspect the current transfer.")
    if (affected or removed) and not (req["preview"] or approval):
        raise ValueError(f"Run update with --preview. {affected} vertices need transfer and {removed} original "
                         "vertices have no direct match. Only the artist can approve that revision.")
    if req["preview"]:
        from .rig_preview import snapshot, compare
        before = snapshot(plans)
    for obj, geometry, uv, result, report in plans:
        _replace(obj, geometry, uv, result, report)
    for obj, values in switches:
        obj["greenware_switch_m"] = values
    coll["greenware_sidecar"] = text
    bpy.context.view_layer.update()
    if native_rig_state(arm) != pose:
        raise ValueError("The posed rig changed during transfer. Check its target dependencies.")
    if req["preview"]:
        receipt["view"] = compare(folder, before, snapshot(plans))
    receipt["approval"] = token
    receipt["preview"] = req["preview"]
    (folder / "transfer.json").write_text(json.dumps(receipt, allow_nan=False, indent=2), encoding="utf8")
    return {"approval": token, "exact": exact, "affected": affected, "unmatched_original": removed}
