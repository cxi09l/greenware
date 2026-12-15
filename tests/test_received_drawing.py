"""The separate local worker draws validated records. No Docker daemon is needed."""
from pathlib import Path

import pytest

from greenware.errors import GreenwareError
from greenware.ops.build import author_asset, draw_asset, run_checked
from greenware.ops.permissions import Snapshot
from greenware.run.geometry import draw_received


def _authored(name):
    program = Path(__file__).parent / "programs" / (name + ".gw.py")
    return author_asset(run_checked(str(program), None, None, trust=False, what="build"))


@pytest.mark.parametrize("name", ["box", "building", "character", "calibrated/mallotus"])
def test_bounded_drawing_keeps_a_native_assets_bytes(name):
    from dataclasses import replace
    made = _authored(name)
    _, _, expected = draw_asset(made)
    snap = Snapshot(None, made.ran.path.parent, made.record.source, made.ran.path.name)
    limited = replace(made, ran=replace(made.ran, execution=snap))
    _, _, actual = draw_asset(limited)
    assert actual["files"].keys() == expected["files"].keys()
    assert [k for k, v in expected["files"].items() if actual["files"][k] != v] == []


def test_host_drawing_has_its_own_deadline():
    made = _authored("box")
    with pytest.raises(GreenwareError, match="more than") as error:
        draw_received(made.record, made.ran.binary, "material", {}, seconds=0.001)
    assert error.value.code == "BAD_RECORD"
