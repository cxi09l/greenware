"""M0-03: the box bundle imports into Godot headless and reads back into a receipt; a second, windowed
run draws the picture, since Godot's headless mode has no renderer."""
from __future__ import annotations

import pytest

from engines.common import box_through

pytestmark = [pytest.mark.engine, pytest.mark.godot]


def test_box_into_godot(workspace):
    report = box_through("godot", "M0-03")
    assert report["renderer"], "the windowed run names its renderer and GPU"
