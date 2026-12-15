"""Create editable Unreal Material Functions in an unused project folder.

Only the two constant expressions in this module supply shader code. A bundle
supplies data, never code. Points and slide values use the author's frame in
metres. Rotate the returned *local* offset to world space for World Position
Offset. Multiply the base colour by Tint before lighting.
"""
import re

import unreal

_MOTION = """
float3 slide = SlideMask.xyz * saturate(Control.w);
float rise = PointPhase.z + slide.z - Control.x;
float phase = PointPhase.w - 0.25 * slide.x;
float beat = sin(6.28318530718 * (Control.z + phase));
float wind = beat * SlideMask.w * rise * rise / Control.y;
float3 delta = slide + float3(0.085, -0.025, 0.0) * wind;
return float3(100.0, -100.0, 100.0) * delta;
"""
_TINT = """
float z = PointPhase.z + SlideMask.z * saturate(Control.w);
return lerp(RootTint.xyz, TipTint.xyz, saturate((z - RootTint.w) / TipTint.w));
"""
_PINS = (
    ("PointPhase", "Author XYZ in metres, phase in turns"),
    ("SlideMask", "Travel in metres, 1 for a moving family or 0 for static"),
    ("Control", "Family anchor Z, positive reference height, clock in turns, slide fraction"),
    ("RootTint", "Linear multiplier at the root, ramp start Z"),
    ("TipTint", "Linear multiplier at the tip, positive ramp height"),
)

_FUNCTIONS = (
    ("MF_GreenwareMotion", "LocalOffsetCm", _PINS[:3], _MOTION),
    ("MF_GreenwareTint", "Tint", _PINS, _TINT),
)


def _connect(source, target, pin):
    if not unreal.MaterialEditingLibrary.connect_material_expressions(source, "", target, pin):
        raise RuntimeError(f"Unreal could not connect {source} to {target} {pin}")


def _custom(node, names, code, output):
    fields = []
    for name in names:
        field = unreal.CustomInput()
        field.set_editor_property("input_name", name)
        fields.append(field)
    node.set_editor_property("inputs", fields)
    node.set_editor_property("code", code)
    node.set_editor_property("output_type", output)
    return node


def _build(folder, name, result, pins, code):
    editor = unreal.MaterialEditingLibrary
    tools = unreal.AssetToolsHelpers.get_asset_tools()
    fn = tools.create_asset(name, folder, unreal.MaterialFunction, unreal.MaterialFunctionFactoryNew())
    if not fn:
        raise RuntimeError(f"Could not create {folder}/{name}")
    make = editor.create_material_expression_in_function
    shader = _custom(make(fn, unreal.MaterialExpressionCustom, -360, 0), [key for key, _ in pins],
                     code, unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    shader.set_editor_property("description", result)
    for n, (key, desc) in enumerate(pins):
        node = make(fn, unreal.MaterialExpressionFunctionInput, -860, n*235-235)
        node.set_editor_property("input_name", key)
        node.set_editor_property("description", desc)
        node.set_editor_property("sort_priority", n)
        node.set_editor_property("input_type", unreal.FunctionInputType.FUNCTION_INPUT_VECTOR4)
        _connect(node, shader, key)
    output = make(fn, unreal.MaterialExpressionFunctionOutput, 0, 0)
    output.set_editor_property("output_name", result)
    _connect(shader, output, "")
    editor.update_material_function(fn)
    if not unreal.EditorAssetLibrary.save_loaded_asset(fn):
        raise RuntimeError(f"Could not save {folder}/{name}")
    return fn


def create_behaviours(folder="/Game/Greenware/Behaviours"):
    """Return motion and tint. Refuse to replace either function, even after an edit."""
    if not re.fullmatch(r"/Game(?:/[a-zA-Z0-9_]+)+", folder):
        raise ValueError("Choose a folder under /Game using letters, digits and underscores.")
    for name, *_ in _FUNCTIONS:
        path = f"{folder}/{name}"
        if unreal.EditorAssetLibrary.does_asset_exist(path):
            raise ValueError(f"{path} already exists. Use the existing functions or choose another folder.")
    return tuple(_build(folder, *spec) for spec in _FUNCTIONS)
