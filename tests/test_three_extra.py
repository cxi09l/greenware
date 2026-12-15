"""M1-57: playwright is the extra `greenware[three]`. Without it, building and drawing work, and three.js says how to
install it."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import greenware
from greenware.errors import GreenwareError
from greenware.matrix import run

BLOCKED_DRAW = """
import sys
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] == "playwright":
            raise ImportError("blocked: " + name)
sys.meta_path.insert(0, Block())
import greenware
built = greenware.build("programs/box.gw.py", out="out_plain")
drawn = greenware.sheet(built.bundle, sides=["front"])
assert drawn.pictures, "nothing was drawn"
loaded = sorted(m for m in sys.modules if m.split(".")[0] == "playwright")
assert not loaded, loaded
print("ok")
"""


def test_missing_playwright_is_a_plain_refusal_with_a_working_next_step(workspace, monkeypatch):
    built = greenware.build("programs/box.gw.py", out="out_three")
    monkeypatch.setattr(run, "engine_path", lambda engine: Path("chrome"))
    for name in [m for m in sys.modules if m.split(".")[0] == "playwright"]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "playwright", None)  # an import now fails
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    with pytest.raises(GreenwareError) as caught:
        run.run_engine("three", Path(built.bundle), workspace / "matrix_out")
    error = caught.value
    assert error.code == "ENGINE_NOT_FOUND"
    assert "playwright" in error.message and "three.js" in error.message
    assert error.next.count('uv pip install --python "') == 1
    assert f'uv pip install --python "{sys.executable}" "playwright>=1.65"' in error.next


def test_building_and_drawing_an_asset_import_no_playwright(workspace):
    done = subprocess.run([sys.executable, "-c", BLOCKED_DRAW], cwd=workspace, capture_output=True, text=True,
                          timeout=600)
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stdout + done.stderr
