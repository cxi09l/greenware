"""A bare SDK traceback should include the recovery advice CLI and MCP users see."""
import traceback
from pathlib import Path

import pytest
import greenware

from greenware.errors import GreenwareError


def test_sdk_next_step_is_visible_without_changing_structured_errors():
    step = "give size 512 or less"
    error = GreenwareError("BAD_ARGUMENT", "sheet too large", step)
    assert "".join(traceback.format_exception(error)).count("next: " + step) == 1
    assert str(error) == "BAD_ARGUMENT: sheet too large"
    assert error.to_json() == {"error": {"code": "BAD_ARGUMENT", "message": "sheet too large", "next": step}}
    assert "next:" not in "".join(traceback.format_exception(GreenwareError("BAD_ARGUMENT", "missing view")))


def test_changed_dependency_is_distinguished_from_changed_program(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    greenware.init(path="studio")
    monkeypatch.chdir(tmp_path / "studio")
    script = Path("programs/prop.gw.py")
    script.parent.mkdir(exist_ok=True)
    script.write_text("from greenware import Asset, box\nimport dimensions\n\n"
                      "def build(p):\n    a = Asset('prop')\n"
                      "    a.part(box(dimensions.WIDTH, .2, .1), group='base', material='wood')\n"
                      "    return a\n", encoding="utf-8")
    helper = script.with_name("dimensions.py")
    helper.write_bytes(b"WIDTH = .40\n")
    base = greenware.build(program=script.as_posix()).source
    helper.write_bytes(b"WIDTH = .65\n")
    with pytest.raises(GreenwareError, match="local input changed") as caught:
        greenware.edit(program=script.as_posix(), base=base, replacements=[{"old": "'base'", "new": "'body'"}])
    assert caught.value.code == "PROGRAM_CHANGED" and "new history" in caught.value.next
    assert "'base'" in script.read_text(encoding="utf-8")
