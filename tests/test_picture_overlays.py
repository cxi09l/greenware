"""Check overlays against stored collision dimensions and the measured socket frame."""

from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from greenware import Asset, box
from greenware.record.schema import PartsRecord
from greenware.measure.report import attachment_frames
from greenware.view.camera import project
from greenware.view.overlays import _POINT, paint, wire_paths


@pytest.mark.parametrize("shape,count", [
    ({"shape": "box", "size": [4, 2, 6], "center": [1, 2, 3],
      "axes": [[0, 1, 0], [-1, 0, 0], [0, 0, 1]]}, 12),
    ({"shape": "hull", "points": [[x, y, z] for x in (0, 2) for y in (0, 4) for z in (0, 6)]}, 12),
    ({"shape": "capsule", "center": [1, 2, 3], "axis": [0, 1, 0], "length": 2, "radius": 1}, 10),
])
def test_wireframes_use_sidecar_dimensions(shape, count):
    paths = list(wire_paths(shape))
    assert len(paths) == count
    points = np.concatenate(paths)
    lo, hi = ([0, 0, 2], [2, 4, 4]) if shape["shape"] == "capsule" else ([0, 0, 0], [2, 4, 6])
    np.testing.assert_allclose(points.min(axis=0), lo, atol=1e-12)
    np.testing.assert_allclose(points.max(axis=0), hi, atol=1e-12)


def test_overlay_pixels_follow_measured_frame_and_group_filter():
    asset = Asset("overlay")
    socket_part = asset.part(box(0.2, 0.2, 0.2), at=(.3, .4, .2), turn=(20, 30, 35), material="metal", group="one")
    asset.part(box(.2, .2, .2), at=(1, 0, 0), material="metal", group="two")
    asset.attach("tip", on=socket_part, at=(.12, .08, .05))
    record = PartsRecord.model_validate(asset.to_record(source="overlay.gw.py", params={}))
    frame, = attachment_frames(record)
    camera = {"eye": [2, -3, 2], "target": [0, 0, 0], "up": [0, 0, 1], "ortho_height": 2, "size": [256, 256]}
    bundle = SimpleNamespace(sidecar={"gameplay": {"collision": [
        {"shape": "box", "group": "two", "center": [1, 0, 0], "axes": np.eye(3), "size": [.2, .2, .2]}]}})
    image = Image.new("RGB", (256, 256))
    paint(image, {**camera, "parts": [0]}, bundle, record, ["attachments", "colliders"])
    colors = np.asarray(image)
    x, y, _ = project(camera, frame["position_m"])
    assert (colors[int(y)-2:int(y)+3, int(x)-2:int(x)+3] == _POINT).all(axis=2).any()
    assert not (colors == [255, 196, 40]).all(axis=2).any()
    image = Image.new("RGB", (256, 256))
    paint(image, {**camera, "parts": [1]}, bundle, record, ["attachments", "colliders"])
    colors = np.asarray(image)
    gold = (colors == [255, 196, 40]).all(axis=2)
    points = [p for path in wire_paths(bundle.sidecar["gameplay"]["collision"][0]) for p in path]
    projected = np.array([project(camera, p)[:2] for p in points])
    ys, xs = np.nonzero(gold)
    np.testing.assert_allclose([xs.min(), ys.min()], projected.min(axis=0), atol=1)
    np.testing.assert_allclose([xs.max(), ys.max()], projected.max(axis=0), atol=1)

