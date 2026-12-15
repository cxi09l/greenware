"""A game with only the export gets the same native model as its author."""
import hashlib
import json
from pathlib import Path

import pytest

from engines.common import keep
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("three", "godot", "blender", "unity", "unreal")])
def test_each_importer_reads_the_same_model_without_the_author_files(workspace, engine):
    original = sdk("build", program="programs/bracket.gw.py")
    game = sdk("export", bundle=original["bundle"], out="game/bracket", runtime=True)
    assert "error" not in game, game

    def receive(label, result):
        bundle = Path(result["bundle"])
        answer = sdk("matrix", bundle=str(bundle), engines=[engine])
        assert answer.get("ok"), answer
        assert answer["bundle_generation"] == result["bundle_generation"]
        row, = answer["engines"]
        where = bundle / "matrix" / engine
        receipt = json.loads((where / "receipt.json").read_text(encoding="utf8"))
        keep(f"M1-45/{engine}/{label}", {"result.json": answer, "receipt.json": receipt,
                                       **{p.name: p for p in where.glob("*.png")}})
        # The GLB points to a different sidecar. Check the real loaded bytes
        # separately from what the engine actually saw in the model.
        loaded = receipt.pop("loaded")
        assert sorted(i["file"] for i in loaded) == sorted(p.name for p in bundle.glob("*.glb"))
        for item in loaded:
            raw = (bundle / item["file"]).read_bytes()
            assert (hashlib.sha256(raw).hexdigest(), len(raw)) == (item["sha256"], item["bytes"])
        if engine == "three":
            assert receipt["plain"].pop("loaded") == loaded[:1]
            # three.js assigns fresh material UUIDs on every load. Compare
            # the identity relationships across all slots, including sharing.
            from uuid import UUID

            ids = {}
            for slot in sorted(receipt["bound"]):
                for material in receipt["bound"][slot]:
                    key = UUID(material["id"])
                    material["id"] = ids.setdefault(key, len(ids))
        assert receipt.pop("bundle_generation") == result["bundle_generation"]
        receipt.pop("timing_s", None)
        return row["checks"], receipt

    assert receive("full", original) == receive("game", game)
