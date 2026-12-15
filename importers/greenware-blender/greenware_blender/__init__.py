# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Greenware contributors

bl_info = {
    "name": "Greenware",
    "author": "Instrukt Labs",
    "version": (0, 0, 0),
    "blender": (4, 2, 0),
    "location": "File > Import > Greenware bundle, Object > Update placed asset",
    "description": "Import Greenware bundles and update a placed asset from a revised bundle",
    "category": "Import-Export",
}

try:
    import bpy
    from bpy.props import StringProperty
    from bpy_extras.io_utils import ImportHelper
except ImportError:  # imported outside Blender, for tests
    bpy = None

if bpy is not None:

    class GREENWARE_OT_import(bpy.types.Operator, ImportHelper):
        bl_idname = "import_scene.greenware"
        bl_label = "Import Greenware bundle"
        filename_ext = ".gw.json"
        filter_glob: StringProperty(default="*.gw.json", options={"HIDDEN"})

        def execute(self, context):
            from pathlib import Path

            from .transaction import import_bundle

            import_bundle(str(Path(self.filepath).parent))
            return {"FINISHED"}

    class GREENWARE_OT_update(bpy.types.Operator, ImportHelper):
        bl_idname = "import_scene.greenware_update"
        bl_label = "Update placed asset"
        bl_description = "Apply a revised Greenware bundle to the selected installation"
        bl_options = {"REGISTER", "UNDO"}
        filename_ext = ".gw.json"
        filter_glob: StringProperty(default="*.gw.json", options={"HIDDEN"})
        original_filepath: StringProperty(
            name="Original bundle (older placements)", subtype="FILE_PATH", options={"SKIP_SAVE"},
            description="Original .gw.json from the installed revision, used once to verify an older placement")

        @classmethod
        def poll(cls, context):
            return context.mode == "OBJECT" and context.active_object is not None

        def execute(self, context):
            from pathlib import Path
            from .update import update_placed_asset

            try:
                sidecar = Path(self.filepath)
                if not sidecar.is_file() or not sidecar.name.endswith(".gw.json"):
                    raise ValueError("Select the revised bundle's .gw.json file")
                original = Path(bpy.path.abspath(self.original_filepath)) if self.original_filepath else None
                changes = {}
                update_placed_asset(context, sidecar.parent, original, changes=changes)
                for name, (x, y, z) in changes["attachments"].items():
                    self.report({"INFO"}, f"Attachment {name} moved ({x:+.4g}, {y:+.4g}, {z:+.4g}) m in its parent frame")
                for name, action in changes["colliders"].items():
                    self.report({"INFO"}, f"Collider {name} {action}")
            except (OSError, ValueError, RuntimeError) as exc:
                self.report({"ERROR"}, str(exc))
                return {"CANCELLED"}
            return {"FINISHED"}

    def _group_slot_object(context):
        obj = context.active_object
        if obj is not None and obj.type == "MESH" and obj.data.get("greenware_group_slots"):
            groups = obj.data.get("greenware_roles")
            if groups and len(groups) == len(obj.material_slots):
                return obj
        return None

    class GREENWARE_OT_select_group_slot(bpy.types.Operator):
        bl_idname = "object.greenware_select_group_slot"
        bl_label = "Select Greenware Group Slot"
        bl_description = "Select this group's native material slot for editing"
        bl_options = {"INTERNAL"}
        group: StringProperty(name="Group", options={"SKIP_SAVE"})

        @classmethod
        def poll(cls, context):
            return _group_slot_object(context) is not None

        def execute(self, context):
            obj = _group_slot_object(context)
            try:
                obj.active_material_index = list(obj.data["greenware_roles"]).index(self.group)
            except ValueError:
                self.report({"ERROR"}, "The selected Greenware group has no material slot on this mesh")
                return {"CANCELLED"}
            return {"FINISHED"}

    class GREENWARE_PT_group_slots(bpy.types.Panel):
        bl_label = "Greenware Group Slots"
        bl_space_type = "PROPERTIES"
        bl_region_type = "WINDOW"
        bl_context = "material"

        @classmethod
        def poll(cls, context):
            return _group_slot_object(context) is not None

        def draw(self, context):
            obj = _group_slot_object(context)
            for i, (group, slot) in enumerate(zip(obj.data["greenware_roles"], obj.material_slots)):
                row = self.layout.row(align=True)
                button = row.operator(GREENWARE_OT_select_group_slot.bl_idname, text=group,
                                      depress=i == obj.active_material_index)
                button.group = group
                row.label(text=slot.material.name if slot.material else "No material")

    def _menu(self, context):
        self.layout.operator(GREENWARE_OT_import.bl_idname, text="Greenware bundle (.gw.json)")

    def _object_menu(self, context):
        self.layout.operator(GREENWARE_OT_update.bl_idname)

    def register():
        bpy.utils.register_class(GREENWARE_OT_import)
        bpy.utils.register_class(GREENWARE_OT_update)
        bpy.utils.register_class(GREENWARE_OT_select_group_slot)
        bpy.utils.register_class(GREENWARE_PT_group_slots)
        bpy.types.TOPBAR_MT_file_import.append(_menu)
        bpy.types.VIEW3D_MT_object.append(_object_menu)

    def unregister():
        bpy.types.VIEW3D_MT_object.remove(_object_menu)
        bpy.types.TOPBAR_MT_file_import.remove(_menu)
        bpy.utils.unregister_class(GREENWARE_PT_group_slots)
        bpy.utils.unregister_class(GREENWARE_OT_select_group_slot)
        bpy.utils.unregister_class(GREENWARE_OT_update)
        bpy.utils.unregister_class(GREENWARE_OT_import)
