"""Compare Greenware's saved perspective and orthographic poses to a real Blender camera."""
import json
from pathlib import Path
import subprocess

import numpy as np
import pytest
from PIL import Image

from engines.common import keep
from greenware import build, picture
from greenware.matrix.engines import engine_path, importers_root
from greenware.view.camera import project

pytestmark = [pytest.mark.engine, pytest.mark.blender]


def test_saved_camera_pixel_positions_match_blender(workspace):
    made = build("programs/box.gw.py")
    pose = {"eye": [1.2, -1.6, 1.1], "target": [0, 0, .1], "up": [.16, .08, 1], "size": [360, 240]}
    result = picture(made.bundle, views=[{**pose, "fov_deg": 18}, {**pose, "ortho_height": .64}], name="calibration")
    camera_file = Path(result.cameras).resolve()
    side = Path(made.bundle).resolve() / "box.gw.json"
    script = Path(__file__).with_name("blender_wave4_camera.py")
    subprocess.run([str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1",
                    "--python", str(script), "--", str(importers_root()), str(side), str(camera_file), str(workspace)],
                   check=True, timeout=180)
    retained = {"greenware.png": Path(result.pictures[0]), "greenware.cameras.json": camera_file}
    comparison = []
    for i, (view, native) in enumerate(zip(result.views, json.loads(Path("camera-projections.json").read_bytes()), strict=True)):
        assert len(native["vertices"]) == 8
        predicted = np.array([project(view, vertex) for vertex in native["vertices"]])
        blender = np.array(native["pixels"])
        np.testing.assert_allclose(predicted, blender, rtol=0, atol=.002)
        native_file = Path(f"blender-pose-{i}.png")
        with Image.open(native_file) as image:
            alpha = np.array(image.convert("RGBA"))[:, :, 3] > 127
        yy, xx = np.nonzero(alpha)
        bounds = [xx.min(), yy.min(), xx.max()+1, yy.max()+1]
        expected = [*blender[:, :2].min(axis=0), *blender[:, :2].max(axis=0)]
        np.testing.assert_allclose(bounds, expected, rtol=0, atol=2)
        comparison.append({"label": view["label"], "corner_error_px": float(abs(predicted-blender)[:, :2].max()),
                           "native_silhouette_mask_pixels": int(alpha.sum())})
        retained[f"blender-{i}.png"] = native_file
    keep("M1-39/camera", {**retained, "comparison.json": comparison})
