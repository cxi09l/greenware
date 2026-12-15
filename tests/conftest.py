from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROGRAMS = ROOT / "tests" / "programs"


def pytest_configure():
    """Keep the suite's builds off the user's own list of what they have built (greenware.ops.trust)."""
    os.environ.setdefault("GREENWARE_BUILT_LIST", str(Path(tempfile.mkdtemp(prefix="gw-built-")) / "built.txt"))


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """A scratch working directory holding copies of the test programs."""
    progs = tmp_path / "programs"
    shutil.copytree(PROGRAMS, progs)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def validate_glbs(paths: list[Path]) -> list[dict]:
    """The Khronos glTF validator's summary for each GLB."""
    import json
    import os

    node = shutil.which("node")
    assert node, "node is needed for the glTF validator"
    env = {**os.environ, "GW_VALIDATOR_JSON": "1"}
    proc = subprocess.run([node, str(ROOT / "tools" / "validate-gltf.mjs"), *map(str, paths)],
                          capture_output=True, text=True, cwd=ROOT, env=env)
    reports = json.loads(proc.stdout)
    assert len(reports) == len(paths)
    return reports
