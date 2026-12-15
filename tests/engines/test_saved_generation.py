"""A stored revision survives newer work under the same asset name, then a native import."""
from pathlib import Path

import pytest

from engines.common import keep
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("three", "godot", "blender", "unity", "unreal")])
def test_engine_imports_the_reviewed_generation_after_another_build(workspace, engine):
    first = sdk("build", program="programs/box.gw.py", params={"width": .49})
    review = sdk("save", bundle=first["bundle"], generation=first["bundle_generation"], authors=["Workshop"])
    assert review["output_id"] == first["output_id"]
    changed = sdk("build", program="programs/box.gw.py", params={"width": .72})
    assert changed["output_id"] != first["output_id"]
    old = sdk("fetch", revision=review["revision"], out="restored/box")
    answer = sdk("matrix", bundle=old["bundle"], engines=[engine])
    row, = answer["engines"]
    folder = Path(old["bundle"]) / "matrix" / engine
    keep("M1-11/" + engine, {"result.json": answer, "review.json": review,
                             **{p.name: p for p in folder.glob("*.png")}})
    assert row["ok"] and not row["error"], row["mismatches"]
    assert answer["bundle_generation"] == old["bundle_generation"] == first["bundle_generation"]
