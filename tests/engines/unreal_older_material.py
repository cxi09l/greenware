"""Runs inside a dedicated Unreal editor process for one phase of the older-base-material regression.

A project that imported Greenware before M1-01 holds a base material whose BaseColor parameter feeds base colour
directly. The first painted or skinned import must bind vertex colour into it, once, and keep the parameters
that role instances already set.
"""
import json
import os
from pathlib import Path
import sys
import traceback

import unreal

importers = Path(__file__).resolve().parents[2] / "importers"
sys.path[:0] = [str(importers / "greenware-unreal"), str(importers / "shared")]
from greenware_unreal.importer import BASE_MATERIAL, ROOT, import_bundle

assets = unreal.EditorAssetLibrary
mel = unreal.MaterialEditingLibrary


def make_older_base():
    """The base material exactly as the importer made it before M1-01 (main at deacb40)."""
    tools = unreal.AssetToolsHelpers.get_asset_tools()
    mat = tools.create_asset("M_GreenwareLook", ROOT, unreal.Material, unreal.MaterialFactoryNew())
    colour = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, -400, 0)
    colour.set_editor_property("parameter_name", "BaseColor")
    metal = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -400, 200)
    metal.set_editor_property("parameter_name", "Metallic")
    rough = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -400, 300)
    rough.set_editor_property("parameter_name", "Roughness")
    rough.set_editor_property("default_value", 0.5)
    mel.connect_material_property(colour, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(metal, "", unreal.MaterialProperty.MP_METALLIC)
    mel.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    mat.set_editor_property("used_with_skeletal_mesh", True)
    mel.recompile_material(mat)
    assert assets.save_loaded_asset(mat)


def describe() -> dict:
    mat = assets.load_asset(BASE_MATERIAL)
    base = mel.get_material_property_input_node(mat, unreal.MaterialProperty.MP_BASE_COLOR)
    inputs = [n for n in (mel.get_inputs_for_material_expression(mat, base) or []) if n] if base else []
    names = {}
    for prop in ("MP_METALLIC", "MP_ROUGHNESS"):
        node = mel.get_material_property_input_node(mat, getattr(unreal.MaterialProperty, prop))
        names[prop] = str(node.get_editor_property("parameter_name")) if node else None
    colour = [n for n in inputs if isinstance(n, unreal.MaterialExpressionVectorParameter)]
    return {"base_colour": type(base).__name__ if base else None,
            "base_colour_inputs": sorted(type(n).__name__ for n in inputs),
            "colour_parameter": str(colour[0].get_editor_property("parameter_name")) if colour else None,
            "scalars": names, "expressions": mel.get_num_material_expressions(mat),
            "skeletal": bool(mat.get_editor_property("used_with_skeletal_mesh"))}


def run(args):
    phase = args["phase"]
    out = {"engine": unreal.SystemLibrary.get_engine_version(), "pid": os.getpid(), "phase": phase}
    if phase == "older":
        assert not assets.does_asset_exist(BASE_MATERIAL)
        make_older_base()
    else:
        imported = []
        for key in ("skin", "fixed"):
            asset, _ = import_bundle(args["bundles"][key])
            imported.append({"bundle": key, "class": type(asset).__name__, "path": asset.get_path_name()})
        out["imported"] = imported
    out["material"] = describe()
    return out


args = json.loads(os.environ["GREENWARE_OLDER_MATERIAL"])
try:
    receipt = run(args)
except Exception:
    receipt = {"error": traceback.format_exc()}
Path(args["output"]).write_text(json.dumps(receipt, indent=2), encoding="utf-8")
