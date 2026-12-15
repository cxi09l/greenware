"""Native driver for test_blender_saved_update.py. Each invocation starts a fresh Blender."""
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

import bpy

imports, output, phase, *args = sys.argv[sys.argv.index("--") + 1:]
sys.path[:0] = [str(Path(imports) / "greenware-blender"), str(Path(imports) / "shared")]

import greenware_blender
from greenware_blender import importer


def _inventory():
    return {kind: {item.name: item.as_pointer() for item in getattr(bpy.data, kind)}
            for kind in ("collections", "objects", "meshes", "materials", "images", "armatures", "actions")}


def _refusal(operator, path):
    try:
        status = operator(filepath=path)
    except RuntimeError as error:  # bpy raises for an operator reporting ERROR.
        return str(error)
    return "CANCELLED" if status == {"CANCELLED"} else ""


def _stock(good, bad, failure):
    before = _inventory()
    writes = []
    read_mesh = importer._level_object

    def fail_after_creation(*args, **kwargs):
        obj = read_mesh(*args, **kwargs)
        writes.append(obj.name)
        if len(writes) == 2:
            raise RuntimeError("injected after native meshes, objects and role materials were created")
        return obj

    add_gameplay = importer._add_gameplay

    def fail_after_collision(coll, *rest):
        add_gameplay(coll, *rest)
        writes.extend(o.name for c in coll.children for o in c.objects)
        raise RuntimeError("injected after the collision collection, objects and meshes were created")

    make_rig = importer._rig

    def fail_after_rig(coll, obj, glb):
        make_rig(coll, obj, glb)
        writes.extend(o.name for o in coll.objects if o.type == "ARMATURE")
        raise RuntimeError("injected after the armature, its vertex groups and its clip were made")

    op = bpy.ops.import_scene.greenware
    if failure == "after-rig":
        with patch.object(importer, "_rig", fail_after_rig):
            refusal = _refusal(op, bad)
    elif failure == "after-mesh":
        with patch.object(importer, "_level_object", fail_after_creation):
            refusal = _refusal(op, bad)
    elif failure == "after-collision":
        with patch.object(importer, "_add_gameplay", fail_after_collision):
            refusal = _refusal(op, bad)
    else:
        refusal = _refusal(op, bad)
    after = _inventory()
    retry = sorted(op(filepath=good))
    return {"before": before, "after": after, "refusal": refusal, "created_meshes": len(writes),
            "retry": retry, "assets": sum("greenware_sidecar" in c for c in bpy.data.collections)}


def _vector(values):
    return [round(value, 6) for value in values]


def _width(mesh):
    x = [v.co.x for v in mesh.vertices]
    return round(max(x) - min(x), 6)


def _geometry(mesh):
    """Read the native face corners, including their winding, normals and all UV layers."""
    faces = []
    for face in mesh.polygons:
        corners = []
        for index in face.loop_indices:
            vertex = mesh.vertices[mesh.loops[index].vertex_index]
            corners.append([_vector(vertex.co), _vector(mesh.corner_normals[index].vector),
                            [_vector(layer.uv[index].vector) for layer in mesh.uv_layers]])
        faces.append([face.material_index, corners])
    return {"width": _width(mesh), "triangles": len(faces),
            "face_sha256": hashlib.sha256(json.dumps(faces).encode()).hexdigest()}


def _parts(collection):
    root, = [o for o in collection.objects if o.get("greenware_level") == 0]
    drawer, = [o for o in root.children if "greenware_joint" in o]
    socket, = [o for o in drawer.children if "greenware_attachment" in o]
    return root, drawer, socket


def _describe(collection):
    root, drawer, socket = _parts(collection)
    accessory, = socket.children
    parts = {"root": root, "drawer": drawer}
    paint = bpy.data.materials["Kitchen paint"]
    bindings = {}
    for part, obj in parts.items():
        used_slots = sorted({p.material_index for p in obj.data.polygons})
        bindings[part] = [[obj.material_slots[i].link, obj.material_slots[i].material.name] for i in used_slots]
    return {
        "sidecar": json.loads(collection["greenware_sidecar"]),
        "meshes": {part: _geometry(obj.data) for part, obj in parts.items()},
        "ids": [[item.name, item.get("project_marker")] for item in
                (collection, root, root.data, drawer, drawer.data, socket, paint, accessory)],
        "bindings": bindings, "paint_color": _vector(paint.diffuse_color),
        "root_transform": [_vector(root.location), _vector(root.rotation_euler), _vector(root.scale)],
        "drawer_parent": drawer.parent.name, "drawer_matrix": [_vector(row) for row in drawer.matrix_local],
        "joint": drawer["greenware_joint"].to_dict(),
        "socket": socket.name, "socket_parent": socket.parent.name,
        "socket_matrix": [_vector(row) for row in socket.matrix_local],
        "socket_metadata": socket["greenware_attachment"].to_dict(),
        "attachment": [accessory.parent.name, _vector(accessory.location)],
        "attachment_world": _vector(accessory.matrix_world.translation),
        "socket_world": _vector(socket.matrix_world.translation),
    }


def _scene():
    bpy.context.view_layer.update()
    return {c["project_instance"]: _describe(c) for c in bpy.data.collections if "project_instance" in c}


def _install(sidecar):
    before = set(bpy.data.collections)
    assert bpy.ops.import_scene.greenware(filepath=sidecar) == {"FINISHED"}
    collection, = set(bpy.data.collections) - before
    return collection


def _place(blend, sidecar):
    paint = bpy.data.materials.new("Kitchen paint")
    paint.diffuse_color = (0.12, 0.25, 0.6, 1.0)
    paint["project_marker"] = "matched project swatch"
    for name, x in (("placed", 1.25), ("second", 3.5)):
        collection = _install(sidecar)
        collection["project_instance"] = name
        root, drawer, socket = _parts(collection)
        root.location, root.rotation_euler, root.scale = (x, -0.5, 0.75), (0.1, 0.2, -0.4), (1.2, 0.9, 1.05)
        accessory = bpy.data.objects.new(f"{name} kitchen handle", None)
        bpy.context.scene.collection.objects.link(accessory)
        accessory.parent, accessory.location = socket, (0.01, 0.02, 0.03)
        for item in (collection, root, root.data, drawer, drawer.data, socket, accessory):
            item["project_marker"] = f"{name}:{item.id_type}:{item.name}"
        if name == "placed":
            root.data.materials[0] = paint
            drawer.material_slots[0].link = "OBJECT"
            drawer.material_slots[0].material = paint
    scene = _scene()
    assert bpy.ops.wm.save_as_mainfile(filepath=blend) == {"FINISHED"}
    return {"scene": scene}


def _project_data(op, sidecar, placed, root):
    """Give the placed mesh and collection additional users, then give the mesh its own UV data."""
    def attempt():
        ids, scene = _inventory(), _scene()
        refusal = _refusal(op, sidecar)
        return {"refusal": refusal, "unchanged": _inventory() == ids and _scene() == scene}

    linked = bpy.data.objects.new("Project linked copy", root.data)
    bpy.context.scene.collection.objects.link(linked)
    result = {"mesh": attempt(), "mesh_reference": linked.data == root.data}
    bpy.data.objects.remove(linked, do_unlink=True)

    alternate = bpy.data.scenes.new("Alternate kitchen")
    alternate.collection.children.link(placed)
    result["collection"] = attempt()
    result["collection_reference"] = placed in alternate.collection.children[:]
    bpy.data.scenes.remove(alternate)

    uv = root.data.uv_layers.new(name="UV3")
    assert uv.name == "UV3"
    uv.uv[2].vector = (0.375, 0.875)
    uv.active = True
    uv.active_render = True
    result["uv"] = attempt()
    kept = root.data.uv_layers.get("UV3")
    result["uv_preserved"] = bool(kept and kept.active and kept.active_render
                                  and _vector(kept.uv[2].vector) == [0.375, 0.875])
    root.data.uv_layers.remove(kept)
    project_attr = root.data.attributes.new("UV2", "INT", "POINT")
    project_attr.data[0].value = 735
    result["attribute"] = attempt()
    kept_attr = root.data.attributes.get("UV2")
    result["attribute_preserved"] = bool(kept_attr and kept_attr.data_type == "INT" and kept_attr.data[0].value == 735)
    return result


def _saved_step(blend, sidecar=None):
    assert bpy.ops.wm.open_mainfile(filepath=blend) == {"FINISHED"}
    scene = _scene()
    if phase == "reopen":
        return {"scene": scene}
    placed, = [c for c in bpy.data.collections if c.get("project_instance") == "placed"]
    root, _, _ = _parts(placed)
    bpy.ops.object.select_all(action="DESELECT")
    root.select_set(True)
    bpy.context.view_layer.objects.active = root
    if phase == "ambiguous":
        second, = [c for c in bpy.data.collections if c.get("project_instance") == "second"]
        second_root, _, _ = _parts(second)
        second_root.select_set(True)
    op = bpy.ops.import_scene.greenware_update
    if phase == "project_data":
        return _project_data(op, sidecar, placed, root)
    before = _inventory()
    result = {"before": scene}
    if phase == "add_project_uv":
        layer = root.data.uv_layers.new(name="UV2")
        assert layer.name == "UV2"
        layer.uv[2].vector = (0.375, 0.875)
        layer.active = True
        layer.active_render = True
    elif phase == "apply":
        assert op(filepath=sidecar) == {"FINISHED"}
        result["scene"] = _scene()
        assert op(filepath=sidecar) == {"FINISHED"}
        result["retry"] = _scene()
    elif phase == "injected":
        from greenware_blender import update

        write_mesh = update._write_mesh
        writes = []

        def fail_second(target, donor, slots):
            old_width = _width(target)
            write_mesh(target, donor, slots)
            writes.append([old_width, _width(target)])
            if len(writes) == 2:
                raise RuntimeError("injected after writing two existing meshes")

        with patch.object(update, "_write_mesh", fail_second):
            result["refusal"] = _refusal(op, sidecar)
        result["writes"] = writes[:2]
    else:
        result["refusal"] = _refusal(op, sidecar)
    result["same_ids"] = before == _inventory()
    result.setdefault("scene", _scene())
    assert bpy.ops.wm.save_as_mainfile(filepath=blend) == {"FINISHED"}
    return result


def _shapes():
    """Each collision object (M0-19): its parent, its collection and its place in the world."""
    bpy.context.view_layer.update()
    return {o.name: {"parent": o.parent.name if o.parent else None, "collections": [c.name for c in o.users_collection],
                     "data": json.loads(o["greenware_collision"]),
                     "local_vertices": sorted(_vector(v.co) for v in o.data.vertices) if o.type == "MESH" else [],
                     "world": [_vector(row) for row in o.matrix_world]}
            for o in bpy.data.objects if "greenware_collision" in o}


def _crate_place(blend, sidecar):
    """Place the crate, then move and turn its root: each collision object must move with it."""
    assert bpy.ops.import_scene.greenware(filepath=sidecar) == {"FINISHED"}
    coll, = [c for c in bpy.data.collections if "greenware_sidecar" in c]  # its shapes have a collection of their own
    bpy.context.view_layer.update()
    root, = [o for o in coll.objects if o.get("greenware_level") == 0]
    shapes = [o for o in bpy.data.objects if "greenware_collision" in o]
    start, before = root.matrix_world.copy(), {o.name: o.matrix_world.copy() for o in shapes}
    root.location, root.rotation_euler = (1.25, -0.5, 0.75), (0.1, 0.2, -0.4)
    bpy.context.view_layer.update()
    moved = root.matrix_world @ start.inverted()
    off = max(abs(a - b) for o in shapes for got, want in zip(o.matrix_world, moved @ before[o.name])
              for a, b in zip(got, want))
    assert bpy.ops.wm.save_as_mainfile(filepath=blend) == {"FINISHED"}
    return {"root": root.name, "followed_off": off, "shapes": _shapes()}


def _rig_place(blend, sidecar):
    """M0-20: place the figure, then move and turn its root: the armature, its child, must move with it."""
    assert bpy.ops.import_scene.greenware(filepath=sidecar) == {"FINISHED"}
    coll, = [c for c in bpy.data.collections if "greenware_sidecar" in c]
    bpy.context.view_layer.update()
    root, = [o for o in coll.objects if o.get("greenware_level") == 0]
    rig, = [o for o in coll.objects if o.type == "ARMATURE"]
    start, before = root.matrix_world.copy(), rig.matrix_world.copy()
    root.location, root.rotation_euler = (1.25, -0.5, 0.75), (0.1, 0.2, -0.4)
    bpy.context.view_layer.update()
    want = root.matrix_world @ start.inverted() @ before
    off = max(abs(a - b) for got, wanted in zip(rig.matrix_world, want) for a, b in zip(got, wanted))
    action = rig.animation_data.action if rig.animation_data else None
    result = {"root": root.name, "rig": rig.name, "rig_parent": rig.parent.name if rig.parent else None,
              "followed_off": off, "action": action.name if action else None, "clip": dict(rig["greenware_clip"]),
              "groups": sorted(g.name for g in root.vertex_groups),
              "modifiers": [(m.type, m.object.name if m.object else None) for m in root.modifiers]}
    assert bpy.ops.wm.save_as_mainfile(filepath=blend) == {"FINISHED"}
    return result


def _crate_step(blend, sidecar=None):
    """Reopen the saved crate; with a bundle, run Update placed asset on it with the root selected."""
    assert bpy.ops.wm.open_mainfile(filepath=blend) == {"FINISHED"}
    if phase == "crate_reopen":
        return {"shapes": _shapes()}
    root, = [o for o in bpy.data.objects if o.get("greenware_level") == 0]
    bpy.ops.object.select_all(action="DESELECT")
    root.select_set(True)
    bpy.context.view_layer.objects.active = root
    before = _inventory()
    if phase == "collider_rollback":
        from greenware_blender.collider_update import ColliderChanges
        apply = ColliderChanges.apply

        def partial(changes, asset):
            apply(changes, asset)
            raise RuntimeError("injected after native collider edits")

        with patch.object(ColliderChanges, "apply", partial):
            refusal = _refusal(bpy.ops.import_scene.greenware_update, sidecar)
    else:
        refusal = _refusal(bpy.ops.import_scene.greenware_update, sidecar)
    result = {"refusal": refusal, "same_ids": before == _inventory(), "shapes": _shapes()}
    assert bpy.ops.wm.save_as_mainfile(filepath=blend) == {"FINISHED"}
    return result


def _m1_snapshot():
    bpy.context.view_layer.update()
    root, = [o for o in bpy.data.objects if o.get("greenware_level") == 0]
    lid, = [o for o in root.children if "greenware_joint" in o]
    images = sorted(img.name for img in bpy.data.images if img.packed_file is not None)
    return {
        "root": root.name,
        "root_width": _width(root.data),
        "lid_node": lid.get("greenware_node"),
        "lid_width": _width(lid.data),
        "packed_images": images,
        "roles": list(root.data.get("greenware_roles", [])),
    }


def _m1_place(blend, sidecar):
    assert bpy.ops.import_scene.greenware(filepath=sidecar) == {"FINISHED"}
    snap = _m1_snapshot()
    assert bpy.ops.wm.save_as_mainfile(filepath=blend) == {"FINISHED"}
    return snap


def _m1_step(blend, sidecar=None):
    assert bpy.ops.wm.open_mainfile(filepath=blend) == {"FINISHED"}
    if phase == "m1_reopen":
        return _m1_snapshot()
    root, = [o for o in bpy.data.objects if o.get("greenware_level") == 0]
    bpy.ops.object.select_all(action="DESELECT")
    root.select_set(True)
    bpy.context.view_layer.objects.active = root
    before = _inventory()
    refusal = _refusal(bpy.ops.import_scene.greenware_update, sidecar)
    result = {"refusal": refusal, "same_ids": before == _inventory(), "scene": _m1_snapshot()}
    assert bpy.ops.wm.save_as_mainfile(filepath=blend) == {"FINISHED"}
    return result


greenware_blender.register()
if phase == "stock":
    result = _stock(*args)
elif phase == "place":
    result = _place(*args)
elif phase == "clean":
    root, drawer, _ = _parts(_install(*args))
    result = {"root": _geometry(root.data), "drawer": _geometry(drawer.data)}
elif phase in ("project_data", "add_project_uv", "colliding_uv", "corrupt", "ambiguous", "incompatible",
               "injected", "apply", "reopen", "gameplay"):
    result = _saved_step(*args)
elif phase == "crate_place":
    result = _crate_place(*args)
elif phase in ("crate_update", "crate_reopen", "rig_update", "collider_rollback"):
    result = _crate_step(*args)
elif phase == "rig_place":
    result = _rig_place(*args)
elif phase == "m1_place":
    result = _m1_place(*args)
elif phase in ("m1_update", "m1_reopen"):
    result = _m1_step(*args)
else:
    raise ValueError(phase)
Path(output).write_text(json.dumps(result, indent=2), encoding="utf-8")
