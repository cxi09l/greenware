"""A game can load a character redrawn from the record with no supplied executable or mesh."""
from pathlib import Path

import pytest

from engines.common import keep
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("three", "godot", "blender", "unity", "unreal")])
def test_import_a_character_redrawn_from_data(workspace, engine):
    built = sdk("build", program="programs/character.gw.py")
    folder = Path("received")
    folder.mkdir()
    for member in Path(built["bundle"]).iterdir():
        if member.name.endswith((".files.json", ".history.json", ".gw.json", ".parts.json", ".parts.bin")):
            (folder / member.name).write_bytes(member.read_bytes())
    preview = sdk("first_look", bundle="received", out="data/character")
    assert "error" not in preview, preview
    assert preview["fingerprint"] == built["fingerprint"]
    result = sdk("matrix", bundle=preview["bundle"], engines=[engine])
    assert result.get("ok"), result
    row, = result["engines"]
    assert row["loaded"] and row["checks"]["skin"]
    assert result["bundle_generation"] == preview["bundle_generation"]
    pictures = Path(preview["bundle"]) / "matrix" / engine
    keep(f"M3-01/{engine}", {"result.json": result, "redrawn.json": preview,
                             **{Path(p).name: Path(p) for p in preview["pictures"]},
                             **{p.name: p for p in pictures.glob("*.png")}})
