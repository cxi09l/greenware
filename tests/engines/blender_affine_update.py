"""Exercise a saved Blender placement with affine transforms and inbound collider references."""
import json
import os
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

imports, report_path, phase, original, revised = sys.argv[sys.argv.index("--") + 1:]
sys.path[:0] = [str(Path(imports) / "greenware-blender"), str(Path(imports) / "shared")]

import greenware_blender

greenware_blender.register()


def _empty(name, parent=None):
    obj = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent
    return obj


def _placement():
    collection, = [item for item in bpy.data.collections if "greenware_sidecar" in item]
    root, = [obj for obj in collection.objects if obj.get("greenware_level") == 0]
    socket, = [obj for obj in collection.objects if "greenware_attachment" in obj]
    colliders = {json.loads(obj["greenware_collision"])["group"]: obj
                 for obj in collection.all_objects if "greenware_collision" in obj}
    return collection, root, socket, colliders


def _save(name):
    assert bpy.ops.wm.save_as_mainfile(filepath=str(Path(name).resolve())) == {"FINISHED"}


def _open(name):
    assert bpy.ops.wm.open_mainfile(filepath=str(Path(name).resolve())) == {"FINISHED"}
    _, root, _, _ = _placement()
    bpy.ops.object.select_all(action="DESELECT")
    root.select_set(True)
    bpy.context.view_layer.objects.active = root
    bpy.context.view_layer.update()


def _update():
    try:
        result = bpy.ops.import_scene.greenware_update(filepath=revised)
    except RuntimeError as error:
        return str(error).strip()
    assert result == {"FINISHED"}, result
    return None


def _snapshot():
    bpy.context.view_layer.update()
    collection, root, socket, shapes = _placement()
    blocks = {kind: {obj.name: obj.session_uid for obj in getattr(bpy.data, kind)}
              for kind in ("objects", "meshes", "collections", "materials")}
    proxies = {name: (obj.matrix_world.copy(), obj.matrix_parent_inverse.copy(),
                      [vertex.co.copy() for vertex in obj.data.vertices]) for name, obj in shapes.items()}
    return (blocks, collection["greenware_sidecar"], root.matrix_world.copy(), root.data.session_uid,
            socket.matrix_world.copy(), bpy.data.objects["artist_badge"].matrix_world.copy(), proxies)


def _place():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    assert bpy.ops.import_scene.greenware(filepath=original) == {"FINISHED"}
    _, root, socket, shapes = _placement()
    mount = _empty("artist_mount")
    mount.location = (2.1, -.9, 1.25)
    mount.rotation_euler = (.4, -.3, .2)
    mount.scale = (1.4, .7, -1.3)
    root.parent = mount
    root.location = (1.2, .35, .2)
    root.rotation_euler = (-.25, .15, -.4)
    root.scale = (.9, 1.25, 1.12)
    badge = _empty("artist_badge", socket)
    badge.matrix_parent_inverse = Matrix.Translation((.03, -.02, .01)) @ Matrix.Rotation(.4, 4, "Z")
    badge.location = (.04, .015, -.03)
    badge.rotation_euler = (.21, .16, .07)
    _empty("artist_proxy_child", shapes["kept"]).location = (.05, .04, .08)
    _save("base.blend")
    child = _empty("artist_ref_child", shapes["retired"])
    _save("dependent-child.blend")
    bpy.data.objects.remove(child, do_unlink=True)
    constraint = _empty("artist_constraint_owner").constraints.new("COPY_LOCATION")
    constraint.target = shapes["retired"]
    _save("dependent-constraint.blend")
    return {}


def _refuse_delete(kind, owner_name):
    _open(f"dependent-{kind}.blend")
    _, _, _, shapes = _placement()
    retired = shapes["retired"]
    owner = bpy.data.objects[owner_name]
    users = sorted(item.name for item in bpy.data.user_map(subset={retired})[retired])
    assert retired.users == 1 and owner_name in users
    before = _snapshot()
    refusal = _update()
    assert refusal and "Project data depend on collider 'retired'" in refusal, refusal
    assert _snapshot() == before
    target = owner.parent if kind == "child" else owner.constraints[0].target
    assert target == retired
    return {"refusal": refusal, "datablock_users": users, "reference_preserved": True}


def _apply_affine(socket_inverse):
    _open("base.blend")
    _, root, socket, shapes = _placement()
    if socket_inverse is not None:
        socket.matrix_parent_inverse = socket_inverse
    bpy.context.view_layer.update()
    badge = bpy.data.objects["artist_badge"]
    proxy_child = bpy.data.objects["artist_proxy_child"]
    kept = shapes["kept"]
    root_world = root.matrix_world.copy()
    linear = root_world.to_3x3()
    assert linear.determinant() < 0
    ids = [item.session_uid for item in (root, root.data, socket, kept, kept.data, badge, proxy_child)]
    badge_local = badge.matrix_basis.copy()
    badge_inverse = badge.matrix_parent_inverse.copy()
    socket_parent_inverse = socket.matrix_parent_inverse.copy()
    child_local = proxy_child.matrix_basis.copy()
    socket_before = socket.matrix_world.translation.copy()
    badge_before = badge.matrix_world.translation.copy()
    collider_before = kept.matrix_world.translation.copy()
    assert _update() is None
    _, root, socket, shapes = _placement()
    bpy.context.view_layer.update()
    assert set(shapes) == {"kept"}
    kept = shapes["kept"]
    assert [item.session_uid for item in (root, root.data, socket, kept, kept.data, badge, proxy_child)] == ids
    assert root.matrix_world == root_world and root.parent.name == "artist_mount"
    assert socket.matrix_parent_inverse == socket_parent_inverse
    assert badge.parent == socket and badge.matrix_basis == badge_local and badge.matrix_parent_inverse == badge_inverse
    assert proxy_child.parent == kept and proxy_child.matrix_basis == child_local
    assert {round(abs(vertex.co.y), 6) for vertex in kept.data.vertices} == {.05}
    expected_socket = linear @ Vector((.05, -.15, .07))
    expected_collider = linear @ Vector((.04, -.02, .01))
    actual_socket = socket.matrix_world.translation - socket_before
    actual_collider = kept.matrix_world.translation - collider_before
    assert (actual_socket - expected_socket).length < 1e-6
    assert (actual_collider - expected_collider).length < 1e-6
    assert (badge.matrix_world.translation - badge_before - expected_socket).length < 1e-6
    return {"socket_delta_m": list(actual_socket), "collider_delta_m": list(actual_collider),
            "asset_mesh_and_artist_references_preserved": True}


def _advance():
    results = {"child": _refuse_delete("child", "artist_ref_child"),
               "constraint": _refuse_delete("constraint", "artist_constraint_owner"),
               "plain_socket": _apply_affine(None)}
    transformed = Matrix.Translation((.02, -.03, .01)) @ Matrix.Rotation(.71, 4, "Z")
    transformed @= Matrix.Diagonal((.7, 1.2, 1.1, 1))
    results["affine_socket"] = _apply_affine(transformed)
    _save("updated.blend")
    _open("base.blend")
    _, _, socket, shapes = _placement()
    shapes["kept"].matrix_parent_inverse = Matrix.Translation((.33, .08, -.07)) @ Matrix.Rotation(.45, 4, "Z")
    before = _snapshot()
    refusal = _update()
    assert refusal and "Collider 'kept' was edited in Blender" in refusal and _snapshot() == before, refusal
    results["edited_collider"] = {"refusal": refusal, "state_preserved": True}
    _open("base.blend")
    _, _, socket, _ = _placement()
    socket.matrix_parent_inverse = Matrix.Diagonal((1, 0, 1, 1))
    before = _snapshot()
    refusal = _update()
    assert refusal and "invertible parent transform" in refusal and _snapshot() == before, refusal
    results["singular_socket"] = {"refusal": refusal, "state_preserved": True}
    return results


def _reopen():
    _open("updated.blend")
    collection, root, socket, shapes = _placement()
    assert json.loads(collection["greenware_sidecar"]) == json.loads(Path(revised).read_text(encoding="utf-8"))
    assert set(shapes) == {"kept"} and root.parent.name == "artist_mount"
    assert bpy.data.objects["artist_badge"].parent == socket
    assert bpy.data.objects["artist_proxy_child"].parent == shapes["kept"]
    return {"artist_references_preserved": True, "colliders": sorted(shapes)}


result = {"place": _place, "update": _advance, "reopen": _reopen}[phase]()
result["pid"] = os.getpid()
Path(report_path).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
