"""A real project rig. No Greenware update helpers are used to read the file back."""
import hashlib
import json
from pathlib import Path
import sys

import bpy

options = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, options[0])
from greenware_blender.transaction import import_bundle
from greenware_blender.rig_weights import _exact_positions


def by_slot(coll, slot):
    return next(o for o in coll.objects if o.get("greenware_node_level") == 0
                and o.type == "MESH" and o.get("greenware_slot") == slot)


def counts(coll):
    return {o.name: len(o.data.vertices) for o in coll.objects if o.type == "MESH"}


def _painted_seam():
    from greenware_blender.mesh_data import Geometry
    from greenware_blender.rig_weights import plan

    def mesh(corners, v):
        points = [0., 0., 0., 1., 0., 0., 0., 1., 0., 0., 0., 0., -1., 0., 0., 0., -1., 0.]
        tex = [(v if i == 3 else 0., 0.) for i in corners]
        return Geometry((6, 6, 6, 2), [0, 3], {
            "position": ("", "", points), ".corner_vert": ("", "", corners),
            "UV1": ("", "", [0.] * 12), "UV0": ("", "", [x for pair in tex for x in pair])})

    side = {"values": {"part": {"set": 1, "channel": "x"}}}
    parts = {0: {"shape": {"kind": "mesh"}, "group": "hem"}}
    old, new = mesh([0, 1, 2, 3, 4, 5], 1.), mesh([1, 2, 0, 3, 4, 5], 0.)
    paint = [{"cuff": .125 if i == 0 else .875} for i in range(6)]
    _, report = plan(old, new, side, side, [parts, parts], paint)
    assert report["affected"] == report["unmatched_original"] == [0, 3], report


def place(source, original, hook=False):
    _painted_seam()
    seam = [(1., 0., 0.)] * 2
    a, b = {0: (0., 0.), 1: (1., 0.)}, {0: (0., 0.), 1: (0., 0.)}
    for order in ([0, 1], [1, 0]):
        assert _exact_positions(seam, seam, order, order, a, b) == {}
        assert _exact_positions(seam, seam, order, order, b, a) == {}
        assert _exact_positions(seam, seam, order, order, a, a) == {0: 0, 1: 1}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    main = import_bundle(original)
    other = import_bundle(original)
    root = by_slot(main, None)
    root.name = "Window display"
    root.location = (2.75, -1.5, .25)
    root.rotation_euler.z = .57
    root["wardrobe"] = "weekend"
    shader = root.data.materials[0].node_tree
    for node in list(shader.nodes):
        if node.type == "VERTEX_COLOR":
            shader.nodes.remove(node)
    local = shader.nodes.new("ShaderNodeRGB")
    local.name = "Artist patina"
    shader.links.new(local.outputs[0], shader.nodes["Principled BSDF"].inputs["Base Color"])
    by_slot(other, None).location.x = -2
    by_slot(main, "long_coat").hide_render = True
    by_slot(main, "long_coat").hide_viewport = True
    jacket = by_slot(main, "short_coat")
    jacket.name = "Tailor's cut"
    jacket.material_slots[0].link = "OBJECT"
    jacket.material_slots[0].material = bpy.data.materials.new("Fitted wool")
    jacket.material_slots[0].material.diffuse_color = (.06, .33, .55, 1)
    for obj in (root, jacket):
        for g in obj.vertex_groups:
            g.remove([0])
        obj.vertex_groups["torso"].add([0], .625, "REPLACE")
        obj.vertex_groups["hip"].add([0], .375, "REPLACE")
        cuff = obj.vertex_groups.new(name="Mask")
        cuff.add([0, 1], .63, "REPLACE")
        cuff.lock_weight = True
    arm, = [o for o in main.objects if o.type == "ARMATURE"]
    arm.name = "Coat form controls"
    arm.data.name = "Rig with custom controls"
    arm["control_id"] = "display-178"
    target = bpy.data.objects.new("Look here", None)
    bpy.context.scene.collection.objects.link(target)
    target.location = (3.15, -1.84, .97)
    if hook:
        fastener = jacket.modifiers.new("Pin sleeve", "HOOK")
        fastener.object = target
        fastener.vertex_indices_set([4, 18])
    ctrl = arm.pose.bones["neck"].constraints.new("IK")
    ctrl.name = "Aim collar"
    ctrl.target = target
    ctrl.chain_count = 2
    ctrl.influence = .43
    anim = arm.animation_data
    anim.action.name = "Tailor inspection"
    action = anim.action.copy()
    action.name = "Return to pose"
    tr = anim.nla_tracks.new()
    tr.name = "Project motion"
    strip = tr.strips.new("Hold", 218, action)
    strip.scale = .85
    strip.repeat = 2.5
    tr.mute = True
    bpy.context.scene.frame_set(63)
    bpy.context.view_layer.objects.active = target
    target.select_set(True)
    bpy.ops.wm.save_as_mainfile(filepath=str(source))


def read(source):
    bpy.ops.wm.open_mainfile(filepath=str(source))
    arm = bpy.data.objects["Coat form controls"]
    ctrl = arm.pose.bones["neck"].constraints["Aim collar"]
    coll = arm.users_collection[0]
    other, = [c for c in bpy.data.collections if c != coll and c.get("greenware_sidecar")]
    track = arm.animation_data.nla_tracks["Project motion"]
    strip, = track.strips
    root = by_slot(coll, None)
    coat = by_slot(coll, "short_coat")
    meshes, paint = {}, {}
    for obj in (o for o in coll.objects if o.type == "MESH"):
        xyz = [list(v.co) for v in obj.data.vertices]
        geometry = hashlib.sha256(json.dumps(xyz).encode()).hexdigest()
        meshes[obj.name] = [geometry, len(xyz)]
        paint[obj.name] = [{obj.vertex_groups[g.group].name: g.weight for g in v.groups}
                           for v in obj.data.vertices]
    return {"placement": coll.name, "meshes": meshes, "weights": paint, "other": counts(other),
            "artist": {
                "rig": [arm.name, arm.data.name, arm["control_id"], arm.parent.name],
                "ids": sorted((o.name, o.data.name, o.modifiers["Armature"].object.name) for o in coll.objects
                              if o.type == "MESH" and "Armature" in o.modifiers),
                "pose": [list(arm.pose.bones[k].tail) for k in ("hip", "torso", "neck")],
                "frame": bpy.context.scene.frame_current, "control": [ctrl.type, ctrl.target.name, ctrl.chain_count,
                                                                       ctrl.influence, list(ctrl.target.location)],
                "strip": [arm.animation_data.action.name, strip.action.name, track.mute, strip.frame_start,
                          strip.frame_end, strip.scale, strip.repeat],
                "local": [v for r in root.matrix_world for v in r], "property": root["wardrobe"],
                "material": [coat.material_slots[0].link, coat.material_slots[0].material.name],
                "patina": root.data.materials[0].node_tree.nodes["Principled BSDF"].inputs[
                    "Base Color"].links[0].from_node.name,
                "flags": [coat.vertex_groups["Mask"].lock_weight, by_slot(coll, "long_coat").hide_viewport,
                          by_slot(coll, "long_coat").hide_render, bpy.context.view_layer.objects.active.name],
                "actions": sorted(a.name for a in bpy.data.actions),
                "collections": sorted(c.name for c in bpy.data.collections),
            }}


source = Path(options[1])
if len(options) > 3:
    place(source, Path(options[3]), hook=len(options) > 4)
Path(options[2]).write_text(json.dumps(read(source)), encoding="utf-8")
