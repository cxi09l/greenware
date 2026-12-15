"""A game copy has no scene or asset source programs. Check the meshes the importer loaded."""
import json
from pathlib import Path

import pytest

from engines.common import keep
from helpers.three_ways import sdk
from test_scene_collection import courtyard, revise, saved

pytestmark = pytest.mark.engine


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("three", "godot", "blender", "unreal", "unity")])
def test_import_a_revised_scene_from_the_runtime_copy_alone(courtyard, engine):
    b = revise(courtyard)
    review = saved(b)
    game = sdk("export", revision=review["revision"], out="game", runtime=True)
    assert "error" not in game, game
    assert not list(Path("game").rglob("*.py"))
    side = json.loads(Path("game/square.scene.gw.json").read_bytes())
    assert [r["source"] for r in side["lineage"]] == [courtyard["source"], b["source"]]
    # Unity's helper imports one asset at a time. Exercise both real, distinct meshes.
    folders = [Path("game") / a["bundle"] for a in side["assets"]] if engine == "unity" else [Path("game")]
    for i, folder in enumerate(folders):
        result = sdk("matrix", bundle=str(folder), engines=[engine])
        assert result.get("ok"), result
        if engine != "unity":
            assert result["bundle_generation"] == game["bundle_generation"]
        root = folder / "matrix" / engine
        receipt = json.loads((root / "receipt.json").read_bytes())
        assert receipt["loaded"] and result["engines"][0]["picture"]
        if engine in ("three", "godot", "blender"):
            assert receipt["sheet_light"]["sky"] == "look-1 sky for ambient light and reflections"
        if engine == "godot":
            assert "4x white" in receipt["sheet_light"]["tone"]
        if engine != "unity":
            assert len(receipt["placements"]) == 3
        keep(f"M3-02/{engine}/{i}", {"summary.json": result, "native.json": receipt,
                                      **{p.name: p for p in root.glob("*.png")}})
