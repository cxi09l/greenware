"""Native comparison includes a posed rig, separate far levels and a scene with repeated meshes."""
from pathlib import Path
import json

import pytest

from engines.common import keep
from helpers.three_ways import sdk
from test_compressed_export import model
from test_scene_collection import courtyard

pytestmark = [pytest.mark.engine, pytest.mark.three]


def receive(source, name):
    results = {}
    for label, options in (("normal", {}), ("web", {"compress": "meshopt"})):
        game = sdk("export", bundle=source, out=label, runtime=True, **options)
        assert "error" not in game, game
        mixed = name == "square" and label == "web"
        result = sdk("matrix", bundle=label, engines=["three", "unity", "roblox", "godot"] if mixed else ["three"])
        assert result.get("ok") is not mixed, result
        engine, *others = result["engines"]
        assert engine["ok"], engine
        if mixed:
            assert len(others) == 3 and all("without compress" in e["error"]["next"] for e in others)
        work = Path(label) / "matrix/three"
        native = json.loads((work / "receipt.json").read_bytes())
        files = {p.name: p for p in work.glob("*.png")}
        assert files and native["plain"]["plain"] == (label == "normal")
        if label == "web":
            assert "setMeshoptDecoder" in native["plain"]["without_decoder"]
            assert native["plain"]["decoder"] == "MeshoptDecoder"
        keep(f"M1-50/{name}/{label}", {"summary.json": result, "native.json": native, "copy.json": game, **files})
        results[label] = engine["checks"], native, {k: p.read_bytes() for k, p in files.items()}
    (checks, native, pictures), (other, original, before) = results["web"], results["normal"]
    assert native["loaded"] != original["loaded"]
    assert pictures == before
    assert checks.get("triangles") == other.get("triangles")
    if name == "figure":
        assert checks["skin"]["skinned_by"] == "engine"
        assert len(checks["skin"]["pose_worst_mm"]) == 19
        assert max(checks["skin"]["pose_worst_mm"].values()) <= .5
    if name == "mallotus":
        assert len(native["loaded"]) == 4 and checks["values_worst"]["dry"] <= 1.e-6
    if name == "square":
        assert len(native["placements"]) == 3


@pytest.mark.parametrize("name", ["figure", "mallotus", "tile"])
def test_load_with_the_decoder_and_detect_a_viewer_without_one(workspace, name):
    receive(model(name), name)


def test_web_scene_uses_the_verified_copy_for_every_placement(courtyard):
    receive(courtyard["bundle"], "square")
