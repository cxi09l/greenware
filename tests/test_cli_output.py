"""The CLI JSON result must survive a legacy encoding on a redirected stream."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def test_cli_json_preserves_unicode_with_redirected_cp1252_stdout(tmp_path):
    workspace = tmp_path / "Lồng_2"
    result = subprocess.run(
        [sys.executable, "-m", "greenware", "init", "--path", str(workspace), "--name", "unicode", "--json"],
        env={**os.environ, "PYTHONIOENCODING": "cp1252:strict"},
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr.decode("cp1252")
    assert Path(json.loads(result.stdout)["workspace"]).name == workspace.name
