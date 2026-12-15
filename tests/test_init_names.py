"""A successful workspace init should produce a project uv can resolve."""
import os
from importlib.resources import files
from pathlib import Path
import re
import subprocess
import tomllib

import pytest

from helpers.three_ways import sdk, three_ways


@pytest.mark.parametrize("name", ["asset_", "Asset.", "GREENWARE", "Packaging", "typing_Extensions"])
def test_unusable_explicit_name_is_reported_before_writing(workspace, name):
    result = three_ways("init", path="new", name=name)
    assert result["error"]["code"] == "BAD_NAME"
    assert not (workspace / "new").exists()


@pytest.mark.parametrize(("folder", "expected"), [
    ("Greenware", "greenware-assets"),
    ("numpy", "numpy-assets"),
    ("pytest", "pytest"),
    ("_asset_", "asset"),
    ("room 2 west", "room-2-west"),
])
def test_derived_name_produces_a_resolvable_project(workspace, folder, expected):
    result = sdk("init", path=folder)
    root = workspace / folder
    assert result["name"] == expected
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["name"] == expected
    locked = subprocess.run(["uv", "lock", "--offline"], cwd=root, text=True, capture_output=True,
                            env={**os.environ, "UV_OFFLINE": "1"}, timeout=60)
    assert locked.returncode == 0, locked.stderr
    assert (root / "uv.lock").is_file()


def test_reserved_distribution_names_match_the_locked_runtime_across_platforms():
    # The same release data must be usable by init in a wheel, outside the source checkout.
    command = ["uv", "export", "--frozen", "--offline", "--no-dev", "--no-hashes", "--no-annotate",
               "--no-header", "--no-emit-project", "--format", "requirements.txt"]
    result = subprocess.run(command, cwd=Path(__file__).resolve().parents[1], check=True,
                            capture_output=True, text=True, timeout=60)
    expected = {"greenware"}
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        name, version = line.split("==", 1)
        assert version
        expected.add(re.sub(r"[-_.]+", "-", name).lower())
    stored = files("greenware.ops").joinpath("workspace_dependency_names.txt").read_text(encoding="utf-8")
    assert stored.splitlines() == sorted(expected)
