"""The two M1-49 engine controls import the pavilion built by the actual compiled code."""
import os
from pathlib import Path

import pytest

from engines.common import through
from greenware import _native

pytestmark = pytest.mark.engine


@pytest.fixture
def native_pavilion(workspace, monkeypatch):
    if "triangulate_cap" not in _native.capabilities()["functions"]:
        if os.environ.get("GREENWARE_REQUIRE_NATIVE") == "1":
            pytest.fail("the native trial extension is required for the engine smoke")
        pytest.skip("the optional native trial extension is unavailable")
    monkeypatch.setenv(_native.SWITCH, "1")
    source = Path(__file__).resolve().parents[2] / "tests/fixtures/kept_programs/pavilion.gw.py"
    destination = Path("programs/pavilion.gw.py")
    destination.write_bytes(source.read_bytes())
    return destination.as_posix()


@pytest.mark.blender
def test_native_pavilion_blender(native_pavilion):
    through("blender", native_pavilion, "M1-49")


@pytest.mark.three
def test_native_pavilion_three(native_pavilion):
    through("three", native_pavilion, "M1-49")
