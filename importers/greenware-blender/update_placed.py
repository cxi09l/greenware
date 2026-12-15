"""Blender worker for a headless placed-asset update. The host starts a fresh process for each phase."""
from array import array
import hashlib
import json
import os
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from greenware_blender.update import update_placed_asset


def _native_state(collection):
    """Read the actual saved objects, including artist bindings and children attached outside the collection."""
    objects = {}
    for obj in collection.all_objects:
        row = {
            "parent": obj.parent.name if obj.parent else None,
            "local": [round(v, 6) for line in obj.matrix_basis for v in line],
            "children": sorted(child.name for child in obj.children),
            "materials": [slot.material.name if slot.material else None for slot in obj.material_slots],
        }
        if obj.type == "MESH":
            mesh = obj.data
            positions = array("f", [0]) * (len(mesh.vertices) * 3)
            mesh.vertices.foreach_get("co", positions)
            corners = array("i", [0]) * len(mesh.loops)
            mesh.loops.foreach_get("vertex_index", corners)
            row["geometry"] = hashlib.sha256(positions.tobytes() + corners.tobytes()).hexdigest()
        if obj.type == "ARMATURE" or obj.vertex_groups:
            from greenware_blender.rig_update import native_rig_state
            row["rig"] = native_rig_state(obj)
        objects[obj.name] = row
    return objects


def run(request):
    if bpy.ops.wm.open_mainfile(filepath=request["scene"]) != {"FINISHED"}:
        raise ValueError("Blender could not open the supplied scene")
    candidates = []
    for coll in bpy.context.scene.collection.children_recursive:
        if "greenware_sidecar" not in coll:
            continue
        side = json.loads(coll["greenware_sidecar"])
        if side["asset"] == request["asset"] and (not request["placement"] or coll.name == request["placement"]):
            candidates.append((coll, side))
    if len(candidates) != 1:
        names = ", ".join(c.name for c, _ in candidates)
        raise ValueError(f"Found {len(candidates)} matching Blender placements. Give the exact collection name"
                         + (f" from {names}" if names else " from the saved scene"))
    coll, installed = candidates[0]
    root, = [obj for obj in coll.objects if obj.get("greenware_level") == 0]
    identity = {"placement": coll.name, "root": root.name,
                "root_transform": [float(v) for row in root.matrix_world for v in row]}
    changes = {}
    if request["phase"] == "update":
        # Selection is only needed to target the operator. Restore the artist's selection before saving.
        layer = bpy.context.view_layer
        selected, active = list(bpy.context.selected_objects), layer.objects.active
        try:
            bpy.ops.object.select_all(action="DESELECT")
            root.select_set(True)
            layer.objects.active = root
            original = Path(request["original"]) if request.get("original") else None
            if "source_hash" in request:
                from greenware_blender.rig_update import revise
                changes["rig"] = revise(coll, installed, request)
            else:
                update_placed_asset(bpy.context, Path(request["bundle"]), original, changes=changes)
        finally:
            root.select_set(False)
            for obj in selected:
                obj.select_set(True)
            layer.objects.active = active
        if not request.get("preview") and bpy.ops.wm.save_as_mainfile(
                filepath=request["output_scene"], relative_remap=True) != {"FINISHED"}:
            raise ValueError("Blender could not save the revised placement")
        installed = json.loads(coll["greenware_sidecar"])
    return {**identity, "native_state": _native_state(coll), "fingerprint": installed["fingerprint"], "changes": changes,
            "pid": os.getpid(), "engine_version": bpy.app.version_string}


if __name__ == "__main__":
    request = json.loads(Path(os.environ["GREENWARE_UPDATE_REQUEST"]).read_bytes())
    try:
        result = run(request)
    except Exception as exc:
        Path(request["receipt"]).write_text(json.dumps({"error": str(exc)}), encoding="utf-8")
        raise
    Path(request["receipt"]).write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
