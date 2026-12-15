"""A game receives a renamed, revised object with its author credit, without source programs."""
import json
from pathlib import Path

import pytest

from engines.common import keep
from greenware.bundle.read import read_bundle
from helpers.three_ways import sdk
from test_save import finished

pytestmark = pytest.mark.engine


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("three", "godot", "blender", "unreal", "unity")])
def test_a_remixed_asset_reaches_the_engine_with_the_saved_authors_and_edit(workspace, engine):
    Path(".greenware").mkdir(exist_ok=True)
    Path(".greenware/workspace.json").write_text('{"greenware":"workspace-1","name":"depot"}')
    saved = sdk("save", **finished(.54))
    fork = sdk("remix", revision=saved["revision"], name="parcel", trust=True)
    built = sdk("build", program=fork["program"])
    revised = sdk("edit", program=fork["program"], base=built["source"],
                  replacements=[{"old": "p.width", "new": "p.width * 1.25"}])
    delivery = sdk("export", bundle=revised["bundle"], out="game", runtime=True)
    folder = Path(delivery["bundle"])
    assert not list(folder.rglob("*.py"))
    bundle = read_bundle(folder, runtime=True)
    assert [r["source"] for r in bundle.history] == [saved["source"], built["source"], revised["source"]]
    assert bundle.sidecar["remixed_from"][0]["authors"] == saved["authors"]
    result = sdk("matrix", bundle=str(folder), engines=[engine])
    assert result.get("ok") and result["bundle_generation"] == delivery["bundle_generation"], result
    root = folder / "matrix" / engine
    receipt = json.loads((root / "receipt.json").read_bytes())
    assert receipt["loaded"] and result["engines"][0]["picture"]
    keep(f"M3-03/{engine}", {"summary.json": result, "native.json": receipt, "lineage.json": bundle.history,
                               **{p.name: p for p in root.glob("*.png")}})
