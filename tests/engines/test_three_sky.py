"""An older view file gives the sheet's sky as a curve, with no sky picture. three.js r188 stopped lighting from
LightProbe, which that sky used, so its shaded sides would turn black without an error. Hold the light to the curve."""
from io import BytesIO
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from engines.common import sdk
from greenware.bundle.read import read_bundle
from greenware.matrix.engines import REPO, engine_path
from greenware.matrix.sheet import engine_views
from greenware.matrix.three import LAUNCH_ARGS, _load, _png, serve

pytestmark = [pytest.mark.engine, pytest.mark.three]


def test_a_sky_without_a_picture_still_lights_every_side(workspace):
    from playwright.sync_api import sync_playwright

    bundle = Path(sdk("build", program="programs/box.gw.py")["bundle"]).resolve()
    spec = engine_views("three", read_bundle(bundle))
    del spec["light"]["environment"]
    spec["light"].update(sun_strength=0, sky={"up": [.8] * 3, "horizon": [.4] * 3, "down": [.2] * 3})
    (workspace / "sky").mkdir()
    (workspace / "sky/views.json").write_text(json.dumps(spec), encoding="utf-8")
    server, port = serve({"/repo/importers/": REPO / "importers", "/repo/node_modules/": REPO / "node_modules",
                          "/bundle/": bundle, "/sky/": workspace / "sky"})
    said = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=str(engine_path("three")), headless=True, args=LAUNCH_ARGS)
            page = browser.new_page()
            page.on("console", lambda m: said.append(m.text) if m.type in ("error", "warning") else None)
            got = _load(page, f"http://127.0.0.1:{port}/repo/importers/greenware-three/receipt.html"
                              "?bundle=/bundle/&sidecar=box.gw.json&views=/sky/views.json")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    assert not said, said

    def strength(view):
        image = Image.open(BytesIO(_png(got["sheet"][view]))).convert("RGBA")
        size = image.width
        c = np.asarray(image.crop((size // 2 - 8, size // 2 - 8, size // 2 + 8, size // 2 + 8)), float) / 255
        assert c[..., 3].min() == 1
        rgb = np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)[..., :3].mean((0, 1))
        return rgb[0] - rgb[2]  # the tone curve takes the same amount from red and blue

    front, right, top = (strength(v) for v in ("front", "right", "top"))
    assert front > .02
    assert right == pytest.approx(front, rel=.03)
    assert top / front == pytest.approx(2, rel=.03)
