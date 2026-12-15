"""Evaluate the actual node group in Cycles. Each sample shades a small flat patch."""
import json
from pathlib import Path
import sys

import bpy
import numpy as np

base, bundle, folder = map(Path, sys.argv[sys.argv.index("--")+1:])
sys.path.insert(0, str(base / "importers/greenware-blender"))
from greenware_blender import behaviours, transaction  # noqa: E402

library = behaviours.group()
asset = transaction.import_bundle(str(bundle))
side = json.loads(asset["greenware_sidecar"])
materials = {m for obj in asset.all_objects if obj.type == "MESH" for m in obj.data.materials}
assert len(materials) >= 2
for m in materials:
    g = behaviours.add_nodes(m.node_tree, side, library=library)
    assert g.inputs["Anchor"].is_linked
    assert g.inputs["Slide"].is_linked and g.inputs["Phase"].is_linked and g.inputs["Moving"].is_linked
    assert abs(g.inputs["Height"].default_value - 1.9) < 1e-6

for obj in bpy.context.scene.objects:
    obj.hide_render = True
for obj in asset.all_objects:
    if obj.type == "MESH":
        assert obj.get("greenware_geometry_sha256_v1"), "UV4 is missing from editable geometry"
        attr = obj.data.attributes["greenware_wind"]
        for loop in obj.data.loops:
            part = int(obj.data.uv_layers["UV2"].data[loop.index].uv[0])
            z, moving, _ = attr.data[loop.vertex_index].vector
            assert moving == (part != 0) and abs(z - (.12 if part else 0.)) < 1.e-6
rows = np.fromfile(folder / "fields.bin", dtype="<f4").reshape(-1,5,4)
count = len(rows)
bpy.ops.mesh.primitive_plane_add(size=1)
plane = bpy.context.object
plane.scale = (count, 1, 1)
material = bpy.data.materials.new("Strip readback")
material.use_nodes = True
plane.data.materials.append(material)
nodes = material.node_tree.nodes
links = material.node_tree.links
target = nodes.new("ShaderNodeGroup")
target.node_tree = library
output = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
emit = nodes.new("ShaderNodeEmission")
links.new(emit.outputs[0],output.inputs["Surface"])
for at, names in enumerate([("Point","Phase"),("Slide","Moving"),("Anchor","Height","Turns","Fraction"),
                            ("Root","Start"), ("Tip","Length")]):
    image = bpy.data.images.new(f"samples_{at}", count, 1, alpha=True, float_buffer=True)
    image.colorspace_settings.name = "Non-Color"
    image.alpha_mode = "CHANNEL_PACKED"
    image.pixels.foreach_set(rows[:,at].copy().ravel())
    image.update()
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.interpolation = "Closest"
    if len(names) == 4:
        split = nodes.new("ShaderNodeSeparateXYZ")
        links.new(texture.outputs[0],split.inputs[0])
        for i, name in enumerate(names[:3]):
            links.new(split.outputs[i],target.inputs[name])
    else:
        links.new(texture.outputs[0],target.inputs[names[0]])
    links.new(texture.outputs[1],target.inputs[names[-1]])

scene = bpy.context.scene
bpy.ops.object.camera_add(location=(0,0,5))
scene.camera = bpy.context.object
scene.camera.data.type = "ORTHO"
scene.camera.data.ortho_scale = count
scene.render.engine = "CYCLES"
scene.cycles.samples = 1
scene.cycles.device = "CPU"
scene.cycles.use_denoising = False
scene.render.resolution_percentage = 100
scene.render.resolution_x, scene.render.resolution_y = 8*count, 8
scene.render.image_settings.file_format = "OPEN_EXR"
scene.render.image_settings.color_mode = "RGBA"
scene.render.image_settings.color_depth = "32"
scene.render.film_transparent = True
scene.render.use_compositing = False
scene.render.use_sequencer = False
results = []
for name in ("Offset","Tint"):
    # Bias keeps the signed offsets representable in the surface's emission colour.
    bias = nodes.new("ShaderNodeVectorMath")
    bias.operation = "ADD"
    bias.inputs[1].default_value = (1.,1.,1.)
    links.new(target.outputs[name],bias.inputs[0])
    links.new(bias.outputs[0],emit.inputs["Color"])
    scene.render.filepath = str(folder / f"{name}.exr")
    bpy.ops.render.render(write_still=True)
    data = bpy.data.images.load(scene.render.filepath)
    pixels = np.array(data.pixels[:]).reshape(8, 8*count, 4)[4,4::8,:3]
    results.append(pixels-1)
(folder / "samples.json").write_text(json.dumps(np.column_stack(results).tolist()),encoding="utf-8")
