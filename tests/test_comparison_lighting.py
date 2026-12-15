"""The environment maps come directly from look-1, with no display transform."""
import base64
from types import SimpleNamespace

import pytest

from greenware.matrix import sheet


@pytest.mark.parametrize("engine", ["three", "godot", "blender"])
def test_linear_sky_is_the_same_one_used_by_the_reference(monkeypatch, engine):
    from greenware.view import device

    monkeypatch.setattr(sheet, "views", lambda bundle: [])
    bundle = SimpleNamespace(levels=[None], sidecar={})
    spec = sheet.engine_views(engine, bundle)
    assert spec["size"] == 256
    bundle.sidecar["scene"] = {}
    assert sheet.engine_views(engine, bundle)["size"] == 1024
    pixels = device.sky_picture()
    env = spec["light"]["environment"]
    assert (env["width"], env["height"]) == pixels.size
    assert env["diffuse"] == device.SKY_DIFFUSE
    assert base64.b64decode(env["linear_rgba"]) == pixels.tobytes()
