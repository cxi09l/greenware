"""Check every keyed transform in a scene with a real hillside and repeated spruces."""
import json
from pathlib import Path

import pytest

from engines.common import keep
from helpers.three_ways import sdk
from test_ridge_lake import build_valley

pytestmark = pytest.mark.engine


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("three", "blender", "unreal", "godot")])
def test_grounded_placement_names_transforms_and_shared_geometry(tmp_path, monkeypatch, engine):
    built = build_valley(tmp_path, monkeypatch)
    result = sdk("matrix", bundle=built["bundle"], engines=[engine])
    assert "error" not in result, result
    row, = result["engines"]
    where = Path(built["bundle"]) / "matrix" / engine
    log = where / "log.txt"
    if row["error"] and log.exists():
        print(log.read_text(encoding="utf8", errors="replace")[-2400:])
    assert row["error"] is None, row
    receipt = json.loads((where / "receipt.json").read_bytes())
    keep(f"terrain/{engine}", {"result.json": result, "placement-keys.json": [p["name"] for p in receipt["placements"]],
                               **{p.name: p for p in where.glob("*.png")}})
    assert result["ok"], row["mismatches"]
    side = json.loads((Path(built["bundle"]) / "ridge_lake.scene.gw.json").read_bytes())
    assert row["checks"]["placements"]["count"] == 33
    assert [p["name"] for p in receipt["placements"]] == [p["key"] for p in side["placements"]]
