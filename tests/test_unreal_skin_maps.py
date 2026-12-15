"""Swap-slot GLBs keep their named sections without a second Unreal texture import."""
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


class Settings(SimpleNamespace):
    def get_editor_property(self, key):
        return getattr(self, key)

    def set_editor_property(self, key, value):
        assert hasattr(self, key), key
        setattr(self, key, value)


def pipeline():
    return Settings(
        mesh_pipeline=Settings(combine_skeletal_meshes=True),
        material_pipeline=Settings(import_materials=True, texture_pipeline=Settings(import_textures=True)),
        common_meshes_properties=Settings(recompute_normals=True),
    )


def test_swap_pipeline_keeps_role_maps_out_of_interchange(monkeypatch):
    # Only the fresh import pipeline may change. The project's default is shared.
    default = pipeline()
    default.common_meshes_properties.recompute_normals = False
    stack = []
    ue = MagicMock(
        InterchangeGenericAssetsPipeline=pipeline,
        InterchangePipelineStackOverride=lambda: SimpleNamespace(add_pipeline=stack.append),
        EditorAssetLibrary=SimpleNamespace(does_asset_exist=lambda path: True),
        load_asset=lambda path: default,
    )
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "importers/greenware-unreal"))
    with patch.dict(sys.modules, {"unreal": ue}):
        from greenware_unreal import importer

        monkeypatch.setattr(importer, "unreal", ue)
        monkeypatch.setattr(importer, "_SWAP_CHOICE", [])
        importer._separate_skeletal_meshes()

    active, = stack
    assert not active.material_pipeline.import_materials
    assert not active.material_pipeline.texture_pipeline.import_textures
    assert not active.mesh_pipeline.combine_skeletal_meshes
    assert not active.common_meshes_properties.recompute_normals
    assert default.material_pipeline.import_materials
    assert default.material_pipeline.texture_pipeline.import_textures
    assert default.mesh_pipeline.combine_skeletal_meshes


FLAG = """
import numpy as np
from greenware import Asset, box


def build(p):
    a = Asset("signal")
    lower = a.bone("post", length=.5)
    upper = a.bone("tip", on=lower, length=.3)
    # The redundant pipeline used to save the first map twice and reject the other two.
    colour = np.full((16, 32, 3), (181, 92, 16), dtype=np.uint8)
    normal = np.full((12, 20, 3), (128, 205, 230), dtype=np.uint8)
    packed = np.full((20, 12, 3), (158, 192, 15), dtype=np.uint8)
    a.material("paint", base_map=colour)
    a.material("fabric", normal_map=normal, normal_scale=.8, mr_map=packed,
               occlusion_map=packed, occlusion_strength=.65)
    a.part(box(.06, .06, .8), on=lower, at=(0, 0, .4), group="mast", material="paint")
    a.part(box(.4, .025, .26), on=upper, at=(.23, 0, .15), group="flag", material="fabric")
    a.skin("mast", rigid=lower)
    a.skin("flag", rigid=upper)
    a.slot("banner", groups=["flag"])
    return a
"""


@pytest.mark.engine
@pytest.mark.unreal
def test_unreal_slot_maps_with_mixed_sizes(tmp_path, monkeypatch):
    import greenware
    from greenware.bundle.read import read_bundle
    from greenware.matrix.compare import compare_materials
    from greenware.matrix.run import run_engine

    # Reuse of an intact character would bypass the Interchange import being tested.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GREENWARE_ENGINE_PROJECTS", str(tmp_path))
    result = greenware.build(program="signal.gw.py", text=FLAG)
    bundle = read_bundle(Path(result.bundle))
    out = tmp_path / "engine"
    receipt, _ = run_engine("unreal", bundle.path, out)
    log = (out / "log.txt").read_text("utf8").splitlines()
    issues = [line for line in log if "LogInterchangeEngine: Error:" in line]
    assert not issues, issues[:3]
    # The matrix runner chooses its own destination. Use the real character
    # folder, so the check also catches redundant power-of-two copies there.
    folder = receipt["skin"]["skeleton"].rsplit("/", 1)[0] + "/"
    assert any(folder in line for line in log), folder
    duplicates = [line for line in log if folder in line and ("LogTexture:" in line or "Texture2D " in line)]
    assert not duplicates, duplicates[:3]
    assert set(receipt["materials"]) == {"paint", "fabric"}
    assert receipt["materials"]["paint"]["base_map_size"] == [32, 16]
    for key, size in [("normal", [20, 12]), ("mr", [12, 20]), ("occlusion", [12, 20])]:
        assert receipt["materials"]["fabric"][key + "_map_size"] == size
    errors, _ = compare_materials(receipt, bundle)
    assert not errors, errors
    slot, = receipt["skin"]["slots"]
    assert slot["name"] == "banner" and slot["hides"] and slot["shows"]
