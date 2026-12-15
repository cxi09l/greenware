"""A direct Unity import must check every level before it starts creating game objects."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from conftest import ROOT
from engines.common import keep
from engines.first_asset_cases import BAD_CASES, first_cases
from greenware.bundle.storage import path_lock
from greenware.matrix.engines import engine_path
from greenware.matrix.run import Runner, _unity_project, projects_dir

pytestmark = [pytest.mark.engine, pytest.mark.unity]


def test_unity_checks_every_level_before_first_load(workspace):
    cases = first_cases(workspace)
    exe = engine_path("unity")
    log, out = workspace / "unity.log", cases / "unity.json"
    with path_lock(projects_dir() / "unity-matrix", "engine-project"):
        project = _unity_project(Runner("unity", workspace), exe, ROOT / "importers")
        script = project / "Assets" / "Editor" / "UnityFirstLoad.cs"
        script.parent.mkdir(parents=True, exist_ok=True)
        meta = script.with_suffix(".cs.meta")
        assert not script.exists() and not meta.exists()
        shutil.copy(Path(__file__).with_name("unity_first_load.cs"), script)
        try:
            run = subprocess.run([str(exe), "-batchmode", "-projectPath", str(project), "-executeMethod",
                                  "UnityFirstLoad.Run", "-firstCases", str(cases), ",".join(BAD_CASES),
                                  "-logFile", str(log)], timeout=1800)
            assert run.returncode == 0 and out.is_file(), log.read_text(encoding="utf-8", errors="replace")[-4000:]
        finally:
            script.unlink(missing_ok=True)
            meta.unlink(missing_ok=True)

    result = json.loads(out.read_bytes())
    for name in BAD_CASES:
        row = result[name]
        assert row["message"].startswith("BAD_BUNDLE:"), row
        assert row["roots"] == row["loads"] == row["new_meshes"] == 0, row
    for name in ("relinked", "misnamed"):
        assert "sidecar" in result[name]["message"], result
    for name in ("good", "runtime"):
        row = result[name]
        assert row["asset"] == "bench" and row["roots"] == 1, row
        assert row["levels"] == 3 and row["draws_all"], row
        assert row["widths"] == pytest.approx([1.4, 1.4, 1.4], abs=1e-4), row
        expected = []
        for file in ("bench.glb", "bench.1.glb", "bench.2.glb"):
            data = (cases / name / file).read_bytes()
            expected.append({"file": file, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
        assert row["loaded"] == expected, row
    keep("M0-05", {"unity-first-load.json": result})
