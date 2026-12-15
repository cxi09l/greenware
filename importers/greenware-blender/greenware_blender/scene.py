"""Read full-detail placements from a scene GLB. Each copy owns its transform and pose."""
from __future__ import annotations

import json

import bpy

from . import importer
from .greenware_scene import read_scene
from .transaction import _check_storage


def _placement(glb, where):
    """Give the asset reader a local node table, using the scene's actual meshes, images and binary data."""
    doc = glb.json
    root = where["node"]
    indices = set()
    visit = [root]
    while visit:
        i = visit.pop()
        if i in indices or type(i) is not int or not 0 <= i < len(doc["nodes"]):
            raise ValueError("Invalid scene node tree")
        indices.add(i)
        visit.extend(doc["nodes"][i].get("children", ()))
    lookup = {n: i for i, n in enumerate(sorted(indices))}
    if lookup[root] != 0:
        raise ValueError("Expected each placement's parents before its children")
    nodes = [{**doc["nodes"][n], "children": [lookup[c] for c in doc["nodes"][n].get("children", ())]}
             for n in lookup]
    skins = []
    holders = []
    if "mesh_node" in where:
        holders.append((None, where["mesh_node"]))
    holders.extend(sorted(where.get("slots", {}).items(), key=lambda item: item[1]))
    if holders:
        skin_index = doc["nodes"][holders[0][1]]["skin"]
        skin = doc["skins"][skin_index]
        if not set(skin["joints"]).issubset(lookup):
            raise ValueError("Scene mesh belongs to another skeleton")
        local = {**skin, "joints": [lookup[i] for i in skin["joints"]]}
        if "skeleton" in skin:
            local["skeleton"] = lookup[skin["skeleton"]]
        skins.append(local)
        for slot, n in holders:
            holder = doc["nodes"][n]
            if holder["name"] != nodes[0]["name"] + "." + (slot or "mesh") or holder["skin"] != skin_index:
                raise ValueError("Scene mesh belongs to another skeleton")
            if slot is None:
                nodes[0].update(mesh=holder["mesh"], skin=0)
            else:
                nodes.append({**holder, "name": slot, "skin": 0})
    # Keep material indices local too. Two different assets may use the same material name.
    ids = sorted({node["mesh"] for node in nodes if "mesh" in node})
    for node in nodes:
        if "mesh" in node:
            node["mesh"] = ids.index(node["mesh"])
    meshes, materials, by_id = [], [], {}
    for source in ids:
        mesh = doc["meshes"][source]
        prims = []
        for prim in mesh["primitives"]:
            mid = prim["material"]
            if mid not in by_id:
                by_id[mid] = len(materials)
                materials.append(doc["materials"][mid])
            prims.append({**prim, "material": by_id[mid]})
        meshes.append({**mesh, "primitives": prims})
    # Each placement owns independent Actions. Accessors remain scene-wide, target indices do not.
    clips = []
    prefix = nodes[0]["name"] + "."
    for clip in doc.get("animations", ()):
        channels = []
        for ch in clip["channels"]:
            target = ch["target"]
            if target["node"] in lookup:
                channels.append({**ch, "target": {**target, "node": lookup[target["node"]]}})
        if not channels:
            continue
        if len(channels) != len(clip["channels"]) or not clip["name"].startswith(prefix):
            raise ValueError("Animation belongs to another scene placement")
        clips.append({**clip, "name": clip["name"][len(prefix):], "channels": channels})
    local_doc = {**doc, "nodes": nodes, "skins": skins, "meshes": meshes, "materials": materials, "animations": clips}
    return type(glb)(local_doc, glb.bin), ids


def import_scene(folder, loaded):
    raw, side, glb, assets = read_scene(folder, loaded)
    _check_storage(glb)
    scene = glb.json["scenes"][glb.json["scene"]]
    name = side["scene"]
    coll = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(coll)
    coll["greenware_scene"] = raw.decode("utf-8")
    roots = set(scene["nodes"])
    shared = {}
    for index, p in enumerate(side["placements"]):
        roots.remove(p["node"])
        if "mesh_node" in p:
            roots.remove(p["mesh_node"])
        asset = assets[p["asset"]]
        slots = p.get("slots", {})
        if set(slots) != {s["name"] for s in asset.get("slots", [])}:
            raise ValueError("Scene slot names differ from the asset. Rebuild the scene.")
        for n in slots.values():
            roots.remove(n)
        local, ids = _placement(glb, p)
        top = local.nodes()[0]
        label = top["name"]
        if label != (p.get("key") or f"{asset['asset']}.{index}"):
            raise ValueError("Scene node names a different placement")
        child = bpy.data.collections.new(label)
        coll.children.link(child)
        child["greenware_scene_asset"] = side["assets"][p["asset"]]["bundle"]
        # These placements do not use the saved single-asset update path.
        joints = {j["node"]: j for j in asset.get("joints", [])}
        points = {a["node"]: a for a in asset.get("attachments", [])}
        cache = {i: shared[n] for i, n in enumerate(ids) if n in shared}
        objs = importer._level_objects(label, local, 0, joints, points, shared=cache, side=asset)
        for obj in objs:
            if "greenware_slot" in obj:
                slot = obj["greenware_slot"]
                obj["greenware_node_index"] = slots[slot]
                obj.name = f"{label}.slot.{slot}" if slot.casefold() == "mesh" else f"{label}.{slot}"
            child.objects.link(obj)
        for i, data in cache.items():
            data["greenware_scene_mesh"] = ids[i]
            shared[ids[i]] = data
        if local.json["skins"]:
            child["greenware_sidecar"] = json.dumps(asset)
            importer._rig(child, objs[0], local)
            del child["greenware_sidecar"]
        objs[0].matrix_basis = importer._local_matrix(top)
        objs[0]["greenware_placement"] = label
        objs[0]["greenware_node_index"] = p["node"]
    if roots:
        raise ValueError("Extra scene nodes. Rebuild the scene.")
    return coll
