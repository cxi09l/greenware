"""Scene checks use native world transforms, mesh indices, shared geometry and independent skeletons."""
from __future__ import annotations

import numpy as np

from greenware.bundle.frame import TO_GLTF
from greenware.draw.mesh import place
from greenware.errors import GreenwareError

SUPPORTED = ("three", "blender", "unreal", "godot")


def refusal(bundle, reason: str, *, repair: str = ""):
    from greenware.ops.paths import shown

    first = bundle.sidecar["scene"]["assets"][0]["bundle"]
    return GreenwareError(
        "NO_BUNDLE", f"{bundle.asset} holds a scene. {reason}. Whole scenes use engines=['three', 'blender'] "
        "with the assets' own materials. Godot takes keyed scenes and Unreal takes static scenes.",
        (f"{repair} Or " if repair else "") +
        f"run matrix on one asset, such as {shown(bundle.path / first)}, or use engines=['three', 'blender'] "
        "on the scene with roles={} to ignore project roles")


def for_matrix(opened):
    """Use the same placed meshes as picture. For colour checks identify each material within its own asset."""
    from greenware.bundle.scene import glb_name
    from greenware.ops.scene_ops import picture_source

    side = opened.side
    name = opened.found.scene
    if side.get("glb") != glb_name(name):
        raise GreenwareError("BAD_BUNDLE", "the scene names the wrong GLB", "rebuild it from its original program")
    bundle = picture_source(opened.found.path, name, opened=opened)[0]
    if "compression" in side:
        bundle.sidecar["compression"] = side["compression"]
    parts, ids = [], {}
    for prim in bundle.levels[0][1]:
        if prim.material not in ids:
            a, mat = prim.material.split(":", 1)
            label = side["assets"][int(a)]["bundle"].split("/")[-1]
            ids[prim.material] = len(parts)
            parts.append({"id": len(parts), "group": f"{label}/{mat}", "material": prim.material})
        prim.uv_sets[1][:, 0] = ids[prim.material]
    # scene_glb appends the full-detail meshes of each distinct asset, in asset order. Derive the
    # expected indices from the asset bundles so swapping meshes in the scene GLB cannot fool this check.
    meshes, offset = [], 0
    counts = {name: [] for name in SUPPORTED}
    sources, static = [], True
    slot_meshes = []
    for asset, row in zip(opened.assets, side["assets"]):
        source = asset.levels[0][0]["meshes"]
        doc = asset.levels[0][0]
        named = {n["name"]: n["mesh"] for n in doc["nodes"] if "mesh" in n}
        slot_meshes.append({s["name"]: offset + named[s["node"]] for s in asset.sidecar.get("slots", [])})
        count = len(source)
        counts["blender"].append(count)
        counts["unreal"].append(count)
        counts["godot"].append(count)
        static &= not (asset.sidecar.get("joints") or asset.sidecar.get("skeleton") or count != 1)
        sources.extend({"file": f"{row['bundle']}/{level['file']}"} for level in asset.sidecar["levels"])
        counts["three"].append(sum(len(m["primitives"]) for m in source))
        meshes.append(list(range(offset, offset + count)))
        offset += count
    bundle.sidecar.update(scene=side, levels=[{"file": side["glb"]}], parts=parts, mesh_indices=meshes,
                          geometry_counts=counts, slot_meshes=slot_meshes, static_scene=static, nested_levels=sources,
                          rigged=[bool(a.sidecar.get("skeleton")) for a in opened.assets])
    return bundle


def _indices(values):
    return isinstance(values, list) and all(type(i) is int and i >= 0 for i in values)


def compare_placements(engine, receipt, bundle):
    """Compare each placement in its engine's own coordinates. Never infer a pass from a combined bounding box."""
    side = bundle.sidecar["scene"]
    bad, geometry, owners, rigs = [], {}, {}, set()
    if receipt["asset"] != side["scene"]:
        bad.append(f"scene name {receipt['asset']!r}, expected {side['scene']!r}")
    expected = side["placements"]
    rows = receipt.get("placements")
    if not isinstance(rows, list):
        return bad + ["no native placements reported"], {}
    if len(rows) != len(expected):
        bad.append(f"engine found {len(rows)} placements, expected {len(expected)}")
    frame = np.eye(4)
    if engine == "unreal":
        from greenware.matrix.engines import FRAMES

        frame[:3, :3] = FRAMES[engine].axes
        components = receipt.get("instances", [])
        if (not receipt.get("actor") or not receipt.get("map")
                or any(type(receipt.get(k)) is not int for k in ("saved_pid", "reopened_pid"))
                or receipt.get("saved_pid") == receipt.get("reopened_pid")):
            bad.append("no saved map and fresh Unreal editor readback")
        if (not isinstance(components, list) or len(components) != len(side["assets"])
                or any(not isinstance(c, dict) or c.get("instances") != a["placed"] or c.get("asset") != i
                       or not c.get("mesh") or not c.get("component") or (c.get("triangles") or [None])[0] != a["triangles"]
                       for i, (a, c) in enumerate(zip(side["assets"], components)))
                or len({c["mesh"] for c in components}) != len(components)):
            bad.append("the saved map's instanced mesh components differ from the scene's assets")
    if engine in ("three", "godot"):
        frame[:3, :3] = TO_GLTF
    if engine == "three":
        if (receipt.get("plain") or {}).get("triangles") != side["totals"]["triangles"]:
            bad.append("the plain viewer did not draw the scene's triangle count")
    worst = 0.0
    total = 0
    for i, (p, row) in enumerate(zip(expected, rows)):
        a = p["asset"]
        asset = side["assets"][a]
        name = p.get("key") or f"{asset['asset']}.{i}"
        if not isinstance(row, dict):
            bad.append(f"{name}: missing placement data")
            continue
        if (row.get("name") != name or type(row.get("node")) is not int or row["node"] != p["node"]):
            bad.append(f"{name}: expected node {p['node']}, found {row.get('name')!r} at {row.get('node')}")
        meshes = row.get("meshes")
        if not _indices(meshes) or sorted(meshes) != bundle.sidecar["mesh_indices"][a]:
            bad.append(f"{name}: wrong meshes for {asset['bundle']}, found {meshes}")
        triangles = row.get("triangles")
        if type(triangles) is not int or triangles != asset["triangles"]:
            bad.append(f"{name}: found {triangles} triangles, expected {asset['triangles']}")
        else:
            total += triangles
        try:
            actual = np.asarray(row.get("world"))
        except ValueError:
            actual = np.asarray(None)
        target = frame @ place(p["at"], p["turn"]) @ frame.T
        if engine == "unreal":
            target[:3, 3] *= 100.
        if actual.shape != (4, 4) or actual.dtype.kind not in "fiu" or not np.isfinite(actual).all():
            bad.append(f"{name}: invalid world transform")
        else:
            delta = float(np.max(np.abs(actual - target)))
            worst = max(worst, delta)
            if not np.allclose(actual, target, atol=1e-5, rtol=2e-7):
                bad.append(f"{name}: world transform differs by up to {delta:.6g}, expected at={p['at']} turn={p['turn']}")
        data = row.get("geometry")
        count = bundle.sidecar["geometry_counts"][engine][a]
        if not _indices(data) or len(data) != count or len(set(data)) != count:
            bad.append(f"{name}: expected {count} distinct geometry IDs for {asset['bundle']}")
        elif sorted(data) != geometry.setdefault(a, sorted(data)):
            bad.append(f"{name}: expected copies of {asset['bundle']} to share geometry")
        elif any(owners.setdefault(item, a) != a for item in data):
            bad.append(f"{name}: geometry for {asset['bundle']} belongs to a different asset")
        bones = row.get("rigs")
        if not _indices(bones) or len(bones) != int(bundle.sidecar["rigged"][a]) or rigs.intersection(bones):
            bad.append(f"{name}: missing, shared or unexpected skeleton")
        else:
            rigs.update(bones)
            expected_slots = {slot: {"node": p.get("slots", {}).get(slot), "mesh": mesh, "rig": bones[0]}
                              for slot, mesh in bundle.sidecar["slot_meshes"][a].items()}
            if row.get("slots", {}) != expected_slots:
                bad.append(f"{name}: wrong slot names, meshes or skeleton for {asset['bundle']}")
    return bad, {"placements": {"count": len(rows), "triangles": total, "assets": len(geometry),
                                "rigs": len(rigs), "max_transform_error": worst}}
