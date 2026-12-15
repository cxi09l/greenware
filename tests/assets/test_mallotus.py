"""The reference tree carries its attached crown, wind data and far levels to every target."""
import json
from pathlib import Path

import pytest

from greenware import Asset, stem
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways

PROGRAM = "programs/mallotus.gw.py"
WIND = {"name": "wind", "beat": "phase", "reference_height": 7.0}


def record_for_tree():
    a = Asset("sapling")
    a.part(stem(7, (0.06, 0.006)), group="culm", material="bark")
    return a


def test_wind_is_optional_and_survives_record_validation():
    asset = record_for_tree()
    assert "behaviours" not in asset.to_record(source="a"*64, params={})
    asset.behaviour("wind", reference_height=7.0)
    raw = asset.to_record(source="a"*64, params={})
    parsed = PartsRecord.model_validate(raw)
    assert [b.model_dump(exclude_none=True) for b in parsed.behaviours] == [WIND]
    raw["behaviours"][0]["reference_height"] = 20.0
    assert asset.to_record(source="a"*64, params={})["behaviours"] == [WIND]
    with pytest.raises(ValueError, match="wind"):
        asset.behaviour("wind", reference_height=4)


@pytest.mark.parametrize("height", [0, -1, True, float("nan"), float("inf"), 1e80, 1e-80, "7"])
def test_invalid_wind_height_rejected_at_author_and_record_boundaries(height):
    asset = record_for_tree()
    with pytest.raises(ValueError):
        asset.behaviour("wind", reference_height=height)
    raw = asset.to_record(source="a"*64, params={})
    with pytest.raises(ValueError):
        PartsRecord.model_validate({**raw, "behaviours": [{**WIND, "reference_height": height}]})


def test_default_height_and_duplicate_declarations_in_a_record():
    asset = record_for_tree()
    asset.behaviour("wind")
    raw = asset.to_record(source="a"*64, params={})
    assert raw["behaviours"] == [{"name": "wind", "beat": "phase"}]
    with pytest.raises(ValueError):
        PartsRecord.model_validate({**raw, "behaviours": [WIND, WIND]})
    with pytest.raises(ValueError):
        record_for_tree().behaviour("breeze")


def test_wind_height_changes_the_public_wind_strip_and_output_identity(workspace):
    from greenware import build, sheet
    from greenware.bundle.read import read_bundle

    program = Path("programs/windy.gw.py")
    program.write_text(
        "from greenware import Asset, stem, ribbon\n"
        "PARAMS = {'reference': 1.0}\n"
        "def build(p):\n"
        "    a = Asset('windy')\n"
        "    b = a.part(stem(0.6, 0.03), group='culm', material='bark')\n"
        "    a.part(ribbon(0.5, 0.2), group='leaf', material='leaf', on=b, along=0.9, turn=(50, 0, 75))\n"
        "    a.behaviour('wind', reference_height=p.reference)\n"
        "    return a\n", encoding="utf-8")
    pictures, ids = [], []
    for height in (1.0, 4.0):
        built = build(str(program), params={"reference": height})
        side = read_bundle(built.bundle).sidecar
        assert side["behaviours"] == [{**WIND, "reference_height": height}]
        ids.append(side["output_id"])
        pictures.append(Path(sheet(built.bundle, wind=True).pictures[0]).read_bytes())
    assert ids[0] != ids[1] and pictures[0] != pictures[1]


@pytest.mark.parametrize("program", [PROGRAM, "programs/calibrated/mallotus.gw.py"])
def test_tree_builds_measures_and_draws_through_three_interfaces(workspace, program):
    result = three_ways("build", program=program)
    folder = Path(result["bundle"])
    side = json.loads((folder / "mallotus.gw.json").read_bytes())
    record = json.loads((folder / "mallotus.parts.json").read_bytes())
    assert side["behaviours"] == record["behaviours"] == [WIND]
    assert record["levels"]["rules"] == {"culm": "keep", "leaf": "thin"}
    leaves = [p for p in record["parts"] if p["group"] == "leaf"]
    assert len(leaves) >= 100 and all(record["parts"][p["on"]]["shape"]["kind"] == "stem" for p in leaves)
    assert {p["material"] for p in record["parts"]} == {"bark", "leaf"}
    assert set(side["values"]) >= {"kind", "part", "dry", "phase"}
    assert side["materials"]["leaf"]["two_sided"]
    measures = three_ways("measure", bundle=folder.as_posix(), detail="full")
    levels = measures["levels"]
    counts = [l["triangles"] for l in levels]
    assert len(counts) == 4 and counts == sorted(set(counts), reverse=True) and counts[0] <= 10_000
    assert all(l["joins"]["count"] > 0 and l["joins"]["largest_m"] < 0.002 for l in levels)
    assert all(l["cover"] and l["silhouette"] for l in levels)
    budget = [t for t in measures["targets"] if t["name"] == "triangles"]
    cover = [t for t in measures["targets"] if t["name"] == "cover_by_band"]
    assert budget and all(t["passed"] and not t["warning"] for t in budget)
    if program == PROGRAM:
        assert [t["level"] for t in cover] == [1, 2, 3] and all(t["warning"] and t["limit"] == .10 for t in cover)
    else:
        assert [t["level"] for t in cover] == [1, 2, 3] and all(t["passed"] and not t["warning"] for t in cover)
        assert [t["limit"] for t in cover] == [.10, .30, .45]  # by level, a proposal
    drawn = three_ways("sheet", bundle=folder.as_posix())
    assert [t["level"] for t in drawn["tiles"] if t["kind"] == "distance"] == [1, 2, 3]
    assert [t["turns"] for t in drawn["tiles"] if t["kind"] == "wind"] == [0, .25, .5, .75]


@pytest.mark.engine
def test_each_engine_imports_the_tree_and_its_far_levels(workspace):
    built = sdk("build", program=PROGRAM)
    matrix = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
    engines = {r["engine"]: r for r in matrix["engines"]}
    assert set(engines) == {"unreal", "unity", "godot", "blender", "three"}
    for name, engine in engines.items():
        assert engine["ok"], (name, engine["error"], engine["mismatches"])
        checks = engine["checks"]
        assert checks["unmatched"] == 0 and checks["far"]["unmatched"] == 0 and checks["far"]["level"] == 3
        assert checks["switch"]["worst_relative"] < .0001
        native = json.loads(Path(engine["receipt"]).read_bytes())
        assert len(native["levels"]) == 4 and native["asset"] == "mallotus"
        objects = sorted(native["objects"], key=lambda obj: obj["level"])
        assert [(obj["name"], obj["level"]) for obj in objects] == [
            ("mallotus", 0), ("mallotus_L1", 1), ("mallotus_L2", 2), ("mallotus_L3", 3)]
        for obj in objects:
            assert set(obj["materials"]) == {"bark", "leaf"}
            if name == "unreal":
                assert obj["full_precision_uvs"] and obj["uv_channels"] == 3 and not obj["lightmap_uvs"]
            else:
                assert len(obj["uv_sets"]) == 3
        for index, measured in [(0, checks), *((int(k), row) for k, row in checks["levels"].items())]:
            assert measured["unmatched"] == 0 and measured["facing"] == 1.0, (name, index)
            assert measured["triangles"]["matched"] == built["levels"][index]["triangles"]
            assert set(measured["values_worst"]) >= {"phase", "kind", "part", "dry"}
            assert max(measured["values_worst"].values()) < 1e-5, (name, index)
        assert set(checks["levels"]) == {"1", "2", "3"}
        assert (Path(engine["receipt"]).parent / native["picture"]).is_file()
