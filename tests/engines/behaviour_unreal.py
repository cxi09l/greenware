"""Run inside a local, disposable Unreal project. Render both published functions."""
import json
import os
from pathlib import Path
import sys
import traceback

import unreal

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "importers/greenware-unreal"))
from greenware_unreal.behaviours import create_behaviours, _connect, _custom  # noqa: E402


def render(world, fn, rows, title):
    edit = unreal.MaterialEditingLibrary
    rt = unreal.RenderingLibrary
    count = len(rows)
    mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
        title, "/Game/Probe", unreal.Material, unreal.MaterialFactoryNew())
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    make = edit.create_material_expression
    uv = make(mat, unreal.MaterialExpressionTextureCoordinate)
    call = edit.create_material_function_call(mat, fn)
    pins = ("PointPhase", "SlideMask", "Control", "RootTint", "TipTint")
    expected = pins[:3] if title == "Motion" else pins
    assert set(edit.get_material_expression_input_names(call)) == set(expected)
    for i, name in enumerate(expected):
        values = ["float4(" + ",".join(format(x, ".9g") for x in row[4*i:4*i+4]) + ")" for row in rows]
        code = "const float4 series[] = {" + ", ".join(values) + "};\n"
        code += f"return series[min((uint)(Tex.x*{count}), {count-1}u)];"
        sample = _custom(make(mat, unreal.MaterialExpressionCustom), ["Tex"], code,
                         unreal.CustomMaterialOutputType.CMOT_FLOAT4)
        _connect(uv, sample, "Tex")
        _connect(sample, call, name)
    out = call
    if title == "Motion":
        # Emissive cannot carry a negative number. Preserve the signed centimetre offset.
        out = _custom(make(mat, unreal.MaterialExpressionCustom), ["Move"],
                      "return 0.5 + Move * 0.005;", unreal.CustomMaterialOutputType.CMOT_FLOAT3)
        _connect(call, out, "Move")
    assert edit.connect_material_property(out, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    edit.recompile_material(mat)
    target = rt.create_render_target2d(world, count, 1, unreal.TextureRenderTargetFormat.RTF_RGBA32F,
                                       unreal.LinearColor(0, 0, 0, 0))
    for _ in range(3):
        rt.draw_material_to_render_target(world, target, mat)
        unreal.AutomationLibrary.finish_loading_before_screenshot()
    colours = rt.read_render_target_raw(world, target, normalize=False)
    assert len(colours) == count
    return [[c.r, c.g, c.b] for c in colours]


def run(folder):
    motion, tint = create_behaviours()
    try:
        create_behaviours()
    except ValueError as exc:
        assert "already exists" in str(exc)
    else:
        raise AssertionError("A second create must refuse to replace either Material Function")
    rows = json.loads((folder / "fields.json").read_bytes())
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    offsets = render(world, motion, rows, "Motion")
    rgb = render(world, tint, rows, "Tint")
    return {"samples": [p + c for p, c in zip(offsets, rgb)], "engine": unreal.SystemLibrary.get_engine_version()}


base = Path(os.environ["GREENWARE_STRIP"])
try:
    (base / "result.json").write_text(json.dumps(run(base)), encoding="utf-8")
except Exception:
    (base / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
    raise
