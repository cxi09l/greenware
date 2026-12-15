"""M0-02: the box bundle imports into Blender headless and reads back into a receipt."""
from __future__ import annotations

import pytest

from engines.common import box_through

pytestmark = [pytest.mark.engine, pytest.mark.blender]


def test_box_into_blender(workspace):
    report = box_through("blender", "M0-02")
    assert report["renderer"] in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "BLENDER_WORKBENCH")
