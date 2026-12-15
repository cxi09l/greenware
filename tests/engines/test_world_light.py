"""Two real project viewports. The haze setting is separate from the neutral comparison camera."""
import json
import os
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image

from greenware.matrix.engines import engine_path
from greenware.matrix.three import _png, _playwright, serve
from engines.common import keep
from test_ridge_lake import build_valley

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.engine


def _godot(bundle, tmp):
    project = tmp / "project"
    shutil.copytree(ROOT / "importers/greenware-godot", project)
    shutil.copy(ROOT / "tests/engines/world_light.gd", project)
    (project / "project.godot").write_text("config_version=5\n[application]\nconfig/name=\"hillside\"\n")
    result = tmp / "native.json"
    done = subprocess.run([str(engine_path("godot")), "--path", str(project), "--position", "-4000,-4000",
                           "--resolution", "960x540", "--script", "res://world_light.gd", "--",
                           str(bundle), str(tmp), str(result)], capture_output=True, text=True, timeout=90)
    assert done.returncode == 0 and result.exists() and "SCRIPT ERROR" not in done.stderr, done.stderr[-2000:]
    return json.loads(result.read_bytes())


def _three(bundle, tmp):
    server, port = serve({"/modules/": ROOT / "node_modules", "/app/": ROOT / "tests/engines",
                          "/importer/": ROOT / "importers/greenware-three", "/bundle/": bundle})
    try:
        with _playwright()() as pw:
            browser = pw.chromium.launch(executable_path=str(engine_path("three")),
                                         headless=os.environ.get("GREENWARE_BROWSER_HEADED") != "1",
                                         args=["--enable-gpu", "--use-angle=default"])
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}/app/world_light.html")
            page.wait_for_function("window.result !== undefined", timeout=60000)
            data = page.evaluate("window.result")
            assert "error" not in data and not errors, (data.get("error"), errors)
            for name, url in data.pop("pictures").items():
                (tmp / f"{name}.png").write_bytes(_png(url))
            browser.close()
            return data
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ("three", "godot")])
def test_selecting_sky_and_fog_is_explicit_and_changes_real_pixels(engine, tmp_path, monkeypatch):
    built = build_valley(tmp_path, monkeypatch)
    expected = built["environment"]
    data = ({"godot": _godot, "three": _three}[engine])(Path(built["bundle"]).resolve(), tmp_path)
    filenames = {k + ".png": tmp_path / (k + ".png") for k in ("lake", "dry", "hill")}
    keep(f"terrain/world-{engine}", {**filenames, "native.json": data})
    assert data["untouched"] and data["placements"] == 33
    if engine == "godot":
        assert data["depth"]
        u = (expected["fog_distance"] - data["start"]) / (data["end"] - data["start"])
        fraction = data["density"] * (u * u * (3 - 2 * u)) ** data["curve"]
        assert fraction == pytest.approx(1 - np.exp(-1))
    else:
        assert data["density"] == pytest.approx(1 / expected["fog_distance"])
    assert data["sky"] == pytest.approx(expected["sky"], abs=.0001)
    assert data["mist"] == pytest.approx(expected["fog"], abs=.0001)
    x, y, z = expected["sun"]
    assert data["toward"] == pytest.approx([x, z, -y])
    assert data["energy"] == pytest.approx(expected["sun_strength"])
    wet, dry, high = [np.array(Image.open(f).convert("RGB"), dtype=float) for f in filenames.values()]
    assert wet.shape == dry.shape == high.shape == (540, 960, 3)
    assert wet.std() > 10. and high.std() > 10.
    assert np.mean(np.max(np.abs(wet - dry), axis=2) > 5) > .12
