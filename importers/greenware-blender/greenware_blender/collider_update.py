"""Prepare and apply a saved placement's collider edits using its authored names."""
from dataclasses import dataclass
import json

import bpy

from .importer import _add_gameplay
from .mesh_data import Geometry


def _objects(collection):
    found = {}
    for obj in collection.all_objects:
        if "greenware_collision" in obj:
            name = json.loads(obj["greenware_collision"])["group"]
            if name in found:
                raise ValueError(f"Two installed colliders claim {name!r}. Restore their original identities")
            found[name] = obj
    return found


@dataclass
class Shape:
    parent: object
    basis: object
    parent_inverse: object
    geometry: object
    display_size: float
    collision: str
    surface: object

    @classmethod
    def read(cls, obj, parent):
        return cls(parent, obj.matrix_basis.copy(), obj.matrix_parent_inverse.copy(),
                   Geometry.read(obj.data) if obj.type == "MESH" else None,
                   obj.empty_display_size, obj["greenware_collision"], obj.get("greenware_surface"))

    def matches(self, reference):
        geometry_matches = (self.geometry is None and reference.geometry is None
                            or self.geometry and reference.geometry and self.geometry.digest() == reference.geometry.digest())
        return (geometry_matches and self.parent == reference.parent and self.basis == reference.basis
                and self.parent_inverse == reference.parent_inverse
                and self.collision == reference.collision and self.surface == reference.surface
                and (self.geometry is not None or self.display_size == reference.display_size))

    def apply(self, obj):
        obj.parent = self.parent
        obj.matrix_parent_inverse = self.parent_inverse
        obj.matrix_basis = self.basis
        obj["greenware_collision"] = self.collision
        if self.surface is not None:
            obj["greenware_surface"] = self.surface
        elif "greenware_surface" in obj:
            del obj["greenware_surface"]
        if self.geometry is not None:
            self.geometry.apply(obj.data)
        else:
            obj.empty_display_size = self.display_size


class ColliderChanges:
    def __init__(self, coll, old, new, staged, installed, incoming):
        self.coll = coll
        self.holder = None
        self.edits = []
        self.additions = []
        self.retired = []
        self.applied = []
        self.names = {}
        old_rows = {s["group"]: s for s in old.get("gameplay", {}).get("collision", [])}
        new_rows = {s["group"]: s for s in new.get("gameplay", {}).get("collision", [])}
        if old_rows == new_rows:
            return
        old_objects, donors = _objects(coll), _objects(staged)
        if old_rows.keys() != old_objects.keys() or new_rows.keys() != donors.keys():
            raise ValueError("The installed collider names differ from the recorded placement. Restore the original proxies")
        holders = {c for obj in old_objects.values() for c in obj.users_collection}
        if holders:
            if len(holders) != 1:
                raise ValueError("Restore the installed collider collection before updating these shapes")
            self.holder, = holders
            if self.holder not in coll.children[:] or self.holder.users != 1 or self.holder.library:
                raise ValueError("The collider collection is shared or linked. Make it local to this placement")
        parent_of = {obj: installed[key] for key, obj in incoming.items()}
        # Recreate the previous authored proxies at rest to detect manual changes, including legacy files.
        reference = bpy.data.collections.new("Greenware collider reference")
        _add_gameplay(reference, old, incoming[0, old["asset"]])
        expected = _objects(reference)
        for name in sorted(old_rows.keys() | new_rows.keys()):
            if old_rows.get(name) == new_rows.get(name):
                continue
            obj, donor = old_objects.get(name), donors.get(name)
            revised = Shape.read(donor, parent_of[donor.parent]) if donor else None
            if obj:
                previous = Shape.read(obj, obj.parent)
                original = expected[name]
                if not previous.matches(Shape.read(original, parent_of[original.parent])):
                    raise ValueError(f"Collider {name!r} was edited in Blender. Keep the placed copy or restore its authored shape")
                if obj.library or obj.override_library or (obj.data and (obj.data.users != 1 or obj.data.library
                        or obj.data.shape_keys or obj.data.is_editmode)):
                    raise ValueError(f"Collider {name!r} uses linked, shared or edited data. Make it local before updating")
                if donor and obj.type == donor.type:
                    self.edits.append((obj, previous, revised))
                    self.names[name] = "changed"
                    continue
                # Blender constraints can reference an object without increasing its users count.
                users = bpy.data.user_map(subset={obj}).get(obj, set())
                if (users.difference({self.holder, bpy.context.scene}) or obj.users != 1 or obj.children or obj.animation_data or obj.constraints or obj.modifiers
                        or obj.rigid_body or obj.vertex_groups or any(not k.startswith("greenware_") for k in obj.keys())):
                    raise ValueError(f"Project data depend on collider {name!r}. Rebind them before removing or replacing it")
                self.retired.append(obj)
            if donor:
                self.additions.append((name, revised))
            self.names[name] = "changed" if obj and donor else "added" if donor else "removed"

    def apply(self, asset):
        if self.additions and self.holder is None:
            self.holder = bpy.data.collections.new(f"{asset}_collision")
            self.coll.children.link(self.holder)
        for obj, previous, revised in self.edits:
            self.applied.append((obj, previous))
            revised.apply(obj)
        for name, revised in self.additions:
            label = f"{asset}_collision_{name}"
            mesh = bpy.data.meshes.new(label) if revised.geometry else None
            obj = bpy.data.objects.new(label, mesh)
            if mesh:
                obj.display_type = "WIRE"
            else:
                obj.empty_display_type = "SINGLE_ARROW"
            obj.hide_render = True
            self.holder.objects.link(obj)
            revised.apply(obj)

    def rollback(self):
        for obj, previous in reversed(self.applied):
            previous.apply(obj)

    def finish(self):
        for obj in self.retired:
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data and not data.users:
                bpy.data.meshes.remove(data)
