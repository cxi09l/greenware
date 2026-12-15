"""MS-09. Exercise an ordinary init without a settings file or a preset path."""
from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from engines.common import ROOT, box_through
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("blender", "three", "godot")])
def test_fresh_workspace_imports_with_no_explicit_path(tmp_path, monkeypatch, engine):
    monkeypatch.chdir(tmp_path)
    for name in ("CHROME", "BLENDER", "GODOT"):
        monkeypatch.delenv("GREENWARE_" + name, raising=False)
    info = sdk("init", path="fresh", targets=[engine])
    monkeypatch.chdir(tmp_path / "fresh")
    assert not Path("engines.local.json").exists()
    shutil.copy2(ROOT / "tests/programs/box.gw.py", "programs")
    if engine not in info["engine_paths"]:
        # A custom install can run the other engine tests with explicit settings. The fresh project must
        # instead receive one actionable refusal when the editor has no standard location on this host.
        bundle = sdk("build", program="programs/box.gw.py")["bundle"]
        (outcome,) = sdk("matrix", bundle=bundle, engines=[engine])["engines"]
        assert outcome["error"]["code"] == "ENGINE_NOT_FOUND"
        assert "GREENWARE_" in outcome["error"]["next"]
        return
    assert engine in sdk("discover", capabilities=True)["capabilities"]["targets"]["runnable"]
    box_through(engine, "MS-09")
