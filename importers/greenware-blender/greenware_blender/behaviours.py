"""Native cycles and Eevee nodes. A project keeps its own BSDF and clock."""
from __future__ import annotations

import bpy


def group():
    """Create a reusable shader group. All positions and directions use local metres and Z up."""
    graph = bpy.data.node_groups.new("Greenware • Wind, far level and colour", "ShaderNodeTree")
    for name, kind, default in (
        ("Point", "Vector", None), ("Phase", "Float", 0.), ("Slide", "Vector", None),
        ("Moving", "Float", 0.), ("Anchor", "Float", 0.), ("Height", "Float", 1.),
        ("Turns", "Float", 0.), ("Fraction", "Float", 0.),
        ("Root", "Vector", (1., 1., 1.)), ("Tip", "Vector", (1., 1., 1.)),
        ("Start", "Float", 0.), ("Length", "Float", 1.),
    ):
        socket = graph.interface.new_socket(name=name, in_out="INPUT", socket_type="NodeSocket" + kind)
        if default is not None:
            socket.default_value = default
        if name in ("Height", "Length"):
            socket.min_value = .000001
    for name in ("Offset", "Tint"):
        graph.interface.new_socket(name=name, in_out="OUTPUT", socket_type="NodeSocketVector")
    rows = {}

    def node(kind, column):
        made = graph.nodes.new(kind)
        made.location = (column*200, -300*rows.get(column, 0))
        rows[column] = rows.get(column, 0) + 1
        return made

    def wire(value, dest):
        if hasattr(value, "node"):
            graph.links.new(value, dest)
        else:
            dest.default_value = value

    def calc(op, left, right=None, *, vector=False, clamp=False):
        column = int(max((s.node.location.x for s in (left, right) if hasattr(s, "node")), default=0)/200) + 1
        math = node("ShaderNodeVectorMath" if vector else "ShaderNodeMath", column)
        math.operation = op
        wire(left, math.inputs[0])
        if right is not None:
            wire(right, math.inputs["Scale"] if op == "SCALE" else math.inputs[1])
        if clamp:
            math.use_clamp = True
        return math.outputs[0]

    def separate(s):
        split = node("ShaderNodeSeparateXYZ", int(s.node.location.x/200)+1)
        wire(s, split.inputs[0])
        return split.outputs

    given = node("NodeGroupInput", 0).outputs
    t = calc("MULTIPLY", given["Fraction"], 1., clamp=True)
    travel = calc("SCALE", given["Slide"], t, vector=True)
    x, _, dz = separate(travel)
    z = calc("ADD", separate(given["Point"])[2], dz)
    phase = calc("SUBTRACT", given["Phase"], calc("MULTIPLY", x, .25))
    radians = calc("MULTIPLY", calc("ADD", given["Turns"], phase), 6.28318530718)
    strength = calc("MULTIPLY", calc("SINE", radians), given["Moving"])
    rise = calc("SUBTRACT", z, given["Anchor"])
    swing = calc("MULTIPLY", strength, calc("DIVIDE", calc("MULTIPLY", rise, rise), given["Height"]))
    wind = calc("SCALE", (.085, -.025, 0.), swing, vector=True)
    motion = calc("ADD", travel, wind, vector=True)
    ramp = calc("DIVIDE", calc("SUBTRACT", z, given["Start"]), given["Length"], clamp=True)
    diff = calc("SUBTRACT", given["Tip"], given["Root"], vector=True)
    tint = calc("ADD", given["Root"], calc("SCALE", diff, ramp, vector=True), vector=True)
    sink = node("NodeGroupOutput", 13).inputs
    wire(motion, sink["Offset"])
    wire(tint, sink["Tint"])
    return graph


def add_nodes(tree, side, *, anchor=None, height=None, library=None):
    """Wire an imported asset's local point and named UVs. Leave project outputs untouched.

    Replace the plain ramp's COLOR_0 multiplier with Tint to vary it during
    sliding. Keep painted vertex colours alone. For true displacement convert
    Offset as an object-space vector. Link your clock and switch to Turns and Fraction.
    """
    if side.get("joints") or side.get("skeleton"):
        raise ValueError("Use group() with asset-space rest coordinates for articulated geometry.")
    wind = next((b for b in side.get("behaviours", []) if b["name"] == "wind"), None)
    ramp = next((b for b in side.get("behaviours", []) if b["name"] == "colour_ramp"), None)
    ref = wind.get("reference_height", height) if wind else 1.
    if ref is None or ref <= 0:
        raise ValueError("Supply the full level-zero height in metres.")
    target = tree.nodes.new("ShaderNodeGroup")
    target.node_tree = library or group()
    target.location = (-200, -300)
    target.inputs["Anchor"].default_value = anchor or 0.
    target.inputs["Height"].default_value = ref
    if ramp and ramp.get("vertex_colour") != "paint_times_tint":
        for socket, key in (("Root", "root"), ("Tip", "tip"), ("Start", "root_height"),
                            ("Length", "reference_height")):
            target.inputs[socket].default_value = ramp[key]
    geo = tree.nodes.new("ShaderNodeNewGeometry")
    geo.location = (-1150, -100)
    local = tree.nodes.new("ShaderNodeVectorTransform")
    local.vector_type = "POINT"
    local.convert_from, local.convert_to = "WORLD", "OBJECT"
    local.location = (-850, -100)
    tree.links.new(geo.outputs["Position"], local.inputs[0])
    tree.links.new(local.outputs[0], target.inputs["Point"])
    columns = {}

    def field(name):
        where = side["values"][name]
        i = where["set"]
        if i not in columns:
            uv = tree.nodes.new("ShaderNodeUVMap")
            uv.uv_map = f"UV{i}"
            uv.location = (-1150, -100-300*i)
            split = tree.nodes.new("ShaderNodeSeparateXYZ")
            split.location = (-850, -100-300*i)
            tree.links.new(uv.outputs[0], split.inputs[0])
            columns[i] = split.outputs
        return columns[i]["xy".index(where["channel"])]

    if wind:
        tree.links.new(field("phase"), target.inputs["Phase"])
        family = tree.nodes.new("ShaderNodeAttribute")
        family.attribute_name = "greenware_wind"
        family.location = (-1150, -1600)
        split = tree.nodes.new("ShaderNodeSeparateXYZ")
        split.location = (-850, -1600)
        tree.links.new(family.outputs["Vector"], split.inputs[0])
        if anchor is None:
            tree.links.new(split.outputs[0], target.inputs["Anchor"])
        tree.links.new(split.outputs[1], target.inputs["Moving"])
    if "slide.x" in side["values"]:
        delta = tree.nodes.new("ShaderNodeCombineXYZ")
        delta.location = (-530, -820)
        for k, c in enumerate("xyz"):
            tree.links.new(field("slide." + c), delta.inputs[k])
        tree.links.new(delta.outputs[0], target.inputs["Slide"])
    return target
