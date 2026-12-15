"""Compare actual evaluated, posed vertices. No project lights, cameras or compositor are used."""
import math

import bpy
from mathutils import Matrix, Vector


def snapshot(plans):
    fields = {}
    saved = []
    for obj, _, _, _, report in plans:
        visible = report["level"] == 0 and not obj.hide_render and obj.visible_get()
        changed = (report["geometry_before"] != report["geometry_after"] or report["affected"]
                   or report["unmatched_original"])
        if visible or changed:
            fields[obj.name] = {"visible": visible, "changed": bool(changed), "slot": obj.get("greenware_slot")}
        # Even hidden garment levels need their evaluated deformations for review.
        saved.append((obj, obj.hide_viewport, obj.hide_get()))
        obj.hide_viewport = False
    try:
        bpy.context.view_layer.update()
        for obj, _, _ in saved:
            obj.hide_set(False)
        bpy.context.view_layer.update()
        deps = bpy.context.evaluated_depsgraph_get()
        for obj, _, _ in saved:
            if obj.name not in fields:
                continue
            evaluated = obj.evaluated_get(deps)
            mesh = bpy.data.meshes.new_from_object(evaluated, depsgraph=deps)
            mesh.transform(evaluated.matrix_world)
            if not mesh.polygons:
                raise ValueError(f"{obj.name} has no posed surface. Show it in this view layer and retry.")
            fields[obj.name]["mesh"] = mesh
    finally:
        for obj, hidden, local in saved:
            obj.hide_set(local)
            obj.hide_viewport = hidden
        bpy.context.view_layer.update()
    return fields


def compare(folder, before, after):
    """One scene-wide view and one close-up per changed mesh, with identical framing for each pair."""
    panels = [[n for n in before if before[n]["visible"]]]
    panels += [[name] for name, field in before.items() if field["changed"] and panels[0] != [name]]
    panels = [p for p in panels if p] or [list(before)]
    columns = math.ceil(math.sqrt(len(panels)))
    rows = math.ceil(len(panels) / columns)
    eye = Vector((.45, -1, .24)).normalized()
    camera = eye.to_track_quat("Z", "Y")
    project = camera.inverted().to_matrix().to_4x4()
    views = []
    for cell, panel in enumerate(panels):
        points = [project @ v.co for group in (before, after) for n in panel for v in group[n]["mesh"].vertices]
        lo = Vector([min(p[i] for p in points) for i in range(3)])
        hi = Vector([max(p[i] for p in points) for i in range(3)])
        scale = .86 / max(.001, *(hi - lo))
        y, x = divmod(cell, columns)
        move = Vector((x - (columns - 1) / 2, (rows - 1) / 2 - y, 0))
        views.append(Matrix.Translation(move) @ Matrix.Scale(scale, 4) @ Matrix.Translation(-(hi + lo) / 2) @ project)
    for name, data in (("before", before), ("after", after)):
        scene = bpy.data.scenes.new("Greenware transfer " + name)
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.render.use_compositing = False
        scene.render.use_sequencer = False
        scene.display.shading.light = "STUDIO"
        scene.display.shading.color_type = "OBJECT"
        scene.display.shading.show_cavity = True
        scene.display.shading.background_type = "WORLD"
        scene.world = bpy.data.worlds.new("Transfer background")
        scene.world.color = (.065, .08, .105)
        for matrix, panel in zip(views, panels):
            for n in panel:
                obj = bpy.data.objects.new(n, data[n]["mesh"])
                obj.matrix_world = matrix
                obj.color = (.06, .4, .67, 1) if data[n]["slot"] else (.78, .6, .36, 1)
                scene.collection.objects.link(obj)
        cam = bpy.data.cameras.new("Transfer")
        cam.type = "ORTHO"
        cam.ortho_scale = max(columns, rows)
        scene.camera = bpy.data.objects.new("Transfer view", cam)
        scene.collection.objects.link(scene.camera)
        scene.camera.location = (0, 0, 4)
        tile = min(520, max(96, 4096 // columns))
        scene.render.resolution_x, scene.render.resolution_y = columns * tile, rows * tile
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = str(folder / (name + ".png"))
        if bpy.ops.render.render(scene=scene.name, write_still=True) != {"FINISHED"}:
            raise ValueError("Blender could not draw the posed weight comparison")
    return {"panels": panels, "columns": columns, "pose": "saved frame, evaluated with project controls",
            "colours": {"blue": "clothing", "ochre": "body"}}
