"""Keep a failed native Blender import from leaving partial data in the project."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy

from . import importer
from .greenware_failed import check_values, refuse_failed
from .mesh_data import BASELINE, Geometry


class DataSnapshot:
    """Remember existing datablocks, including unlinked project objects and unused materials."""

    def __init__(self):
        self.before = {
            kind: {block.session_uid for block in getattr(bpy.data, kind)}
            for kind in ("objects", "collections", "meshes", "materials", "node_groups", "images", "armatures", "actions")
        }

    def discard_new(self):
        """Remove staging objects and collections, then their unused meshes and materials.

        Meshes adopted by an existing object and materials bound to those meshes stay in use.
        Blender may have allocated data before linking it into the new collection.
        """
        for kind, previous in self.before.items():
            blocks = getattr(bpy.data, kind)
            for block in list(blocks):
                if block.session_uid in previous:
                    continue
                if kind in ("objects", "collections") or block.users == 0:
                    blocks.remove(block, do_unlink=True)


def _check_storage(glb):
    """The Blender importer only reads self-contained geometry. Check every range it may decode."""
    doc = glb.json
    buffer, = doc["buffers"]
    length = buffer["byteLength"]
    if not 0 <= length <= len(glb.bin):
        raise ValueError("the GLB binary chunk is shorter than its declared buffer")
    views = doc["bufferViews"]
    for view in views:
        start, size = view.get("byteOffset", 0), view["byteLength"]
        if view["buffer"] != 0 or min(start, size) < 0 or start + size > length:
            raise ValueError("a GLB buffer view lies outside the binary buffer")
    widths = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
    sizes = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
    for acc in doc["accessors"]:
        if not 0 <= acc["bufferView"] < len(views):
            raise ValueError("a GLB accessor names a missing buffer view")
        view = views[acc["bufferView"]]
        size = widths[acc["type"]] * sizes[acc["componentType"]]
        stride = view.get("byteStride", size)
        start, count = acc.get("byteOffset", 0), acc["count"]
        if start < 0 or count < 1 or stride < size or start + (count - 1) * stride + size > view["byteLength"]:
            raise ValueError("a GLB accessor lies outside its buffer view")


def _level_plan(glb, expected_triangles):
    """Read index values before handing them to Blender. Keep the expected native counts for each node."""
    _check_storage(glb)
    doc = glb.json
    nodes = glb.nodes()
    bones = importer.skin_joints(glb)  # a skin's bones become an armature's bones, not objects (M0-20)
    slots = importer.slot_nodes(glb)  # each swap slot's skinned mesh (M1-51): a root, placed in the asset's own
    plan = []
    for index, node in enumerate(nodes):
        parent = node["parent"]
        if index in slots and parent is None:
            parent = 0
        if (index == 0 and parent is not None) or (index and (parent is None or not 0 <= parent < index)):
            raise ValueError("GLB nodes must follow their parent")
        if index in bones:
            continue
        verts = triangles = 0
        if node["mesh"] is not None:
            for prim in doc["meshes"][node["mesh"]]["primitives"]:
                attrs = prim["attributes"]
                vertex_count = doc["accessors"][attrs["POSITION"]]["count"]
                if any(doc["accessors"][acc]["count"] != vertex_count for acc in attrs.values()):
                    raise ValueError("GLB attributes have different vertex counts")
                indices = glb.accessor(prim["indices"]) if "indices" in prim else range(vertex_count)
                if (prim.get("mode", 4) != 4 or not indices or len(indices) % 3
                        or min(indices) < 0 or max(indices) >= vertex_count):
                    raise ValueError("GLB triangle indices do not match the vertices")
                verts += vertex_count
                triangles += len(indices) // 3
        parent_name = nodes[parent]["name"] if parent is not None else None
        plan.append((node["name"], parent_name, node["mesh"] is not None, verts, triangles, parent in bones))
    if expected_triangles <= 0:
        raise ValueError("a Greenware level must draw at least one triangle")
    if not plan or sum(row[4] for row in plan) != expected_triangles:
        raise ValueError("the GLB triangle count differs from the sidecar")
    return plan


def _prepare(folder, stage, loaded=None):
    """Pin the sidecar and GLBs the native importer will read, through the last far level. Each GLB's SHA-256 and
    byte length, of the staged file Blender's glTF importer opens, go in `loaded` when it is given."""
    sides = list(folder.glob("*.gw.json"))
    if len(sides) != 1:
        raise ValueError("the bundle must contain exactly one sidecar (*.gw.json)")
    side_path = sides[0]
    raw = side_path.read_bytes()
    side = json.loads(raw)
    asset = side["asset"]
    if (not isinstance(asset, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", asset)
            or side_path.name != f"{asset}.gw.json" or side.get("greenware") != "sidecar-1" or not side["levels"]):
        raise ValueError("invalid Greenware sidecar name, asset, format or levels")
    refuse_failed(side)
    check_values(side)
    side_digest = hashlib.sha256(raw).hexdigest()
    inventory_name = f"{asset}.files.json"
    if side.get("files") != inventory_name:
        raise ValueError("the sidecar names the wrong file inventory")
    try:
        manifest = json.loads((folder / inventory_name).read_bytes())
    except (OSError, ValueError) as exc:
        raise ValueError(f"Restore the file inventory {inventory_name} from the same build.") from exc
    inventory = manifest.get("files") if isinstance(manifest, dict) else None
    if (not isinstance(inventory, dict) or manifest.get("greenware") != "files-1"
            or manifest.get("asset") != asset or inventory.get(side_path.name) != side_digest):
        raise ValueError("the sidecar differs from the file inventory")
    (stage / side_path.name).write_bytes(raw)
    plans = []
    for i, level in enumerate(side["levels"]):
        name = f"{asset}.{i}.glb" if i else f"{asset}.glb"
        if level["file"] != name:
            raise ValueError(f"level {i} has the wrong filename")
        raw = (folder / name).read_bytes()
        glb = importer.read_glb(raw)
        pointer = glb.json.get("asset", {}).get("extras", {}).get("greenware", {})
        if pointer.get("sidecar") != side_path.name or pointer.get("sha256") != side_digest:
            raise ValueError(f"{name} points to a different sidecar generation")
        plans.append(_level_plan(glb, level["triangles"]))
        if inventory.get(name) != hashlib.sha256(raw).hexdigest():
            raise ValueError(f"{name} differs from the file inventory")
        (stage / name).write_bytes(raw)
        if loaded is not None:  # the staged file itself: what Blender's glTF importer opens
            staged = (stage / name).read_bytes()
            loaded.append({"file": name, "sha256": hashlib.sha256(staged).hexdigest(), "bytes": len(staged)})
    return plans


def _tag_nodes(coll, plans):
    # The native importer appends each level's objects to the collection in GLB node order.
    objects = iter(o for o in coll.objects if "greenware_rig" not in o)  # a skin's armature is no GLB node
    for level, plan in enumerate(plans):
        parents = {}
        arm = next((o for o in coll.objects if "greenware_rig" in o), None)
        for name, parent, is_mesh, vertices, triangles, on_bone in plan:
            obj = next(objects, None)
            expected = arm if on_bone else parents.get(parent)
            if obj is None or obj.parent != expected or (on_bone and obj.parent_bone != parent):
                raise ValueError("imported objects do not match the GLB hierarchy")
            if (obj.type == "MESH") != is_mesh or (is_mesh and (
                len(obj.data.vertices) != vertices or len(obj.data.polygons) != triangles
            )):
                raise ValueError(f"imported geometry for {name!r} differs from the GLB")
            obj["greenware_node"] = name
            obj["greenware_node_level"] = level
            obj["greenware_rest_basis"] = [float(value) for row in obj.matrix_basis for value in row]
            if is_mesh:
                # Older Blender builds may not expose every native array required to verify an update.
                try:
                    obj[BASELINE] = Geometry.read(obj.data).digest()
                except ValueError:
                    pass
            parents[name] = obj
    if next(objects, None) is not None:
        raise ValueError("imported objects differ from the GLB node count")


def import_bundle(bundle_dir, loaded=None, *, geometry_only=False):
    """Import a verified revision as a new collection; remove its allocations on failure. Given a list, `loaded`
    receives each GLB the native importer read: file, sha256 and bytes (the matrix's receipt reports them)."""
    before = DataSnapshot()
    try:
        if any(Path(bundle_dir).glob("*.scene.gw.json")):
            from .scene import import_scene

            return import_scene(Path(bundle_dir), loaded)
        with TemporaryDirectory(prefix="greenware-blender-") as scratch:
            stage = Path(scratch)
            reads = [] if loaded is not None else None
            plans = _prepare(Path(bundle_dir), stage, reads)
            coll = importer._import_staged(str(stage), geometry_only=geometry_only)
            _tag_nodes(coll, plans)
        if loaded is not None:
            loaded.extend(reads)
        return coll
    except BaseException:
        before.discard_new()
        raise
