"""Test attachment annotation on small in-memory picture cells."""
from types import SimpleNamespace

import numpy as np
from PIL import Image
from pytest import approx

from greenware import Asset, box
from greenware.measure.report import attachment_frames
from greenware.record.schema import PartsRecord
from greenware.view.camera import project
from greenware.view.overlays import paint


CAMERA = {"eye": [0., -3., 0.], "target": [0., 0., 0.], "up": [0., 0., 1.],
          "ortho_height": 2., "size": [128, 128]}
BUNDLE = SimpleNamespace(sidecar={})
INK = (252, 249, 231)
FRONT = (100, 236, 154)


def _record(rows):
    asset = Asset("socket_marks")
    for name, position, turn in rows:
        part = asset.part(box(.2, .2, .2), at=position, turn=turn, material="metal", group="body")
        asset.attach(name, on=part)
    return PartsRecord.model_validate(asset.to_record(source="socket_marks.gw.py", params={}))


def _render(record, overlays=(), **camera_opts):
    image = Image.new("RGB", (128, 128))
    paint(image, {**CAMERA, **camera_opts}, BUNDLE, record, overlays)
    return np.asarray(image)


def _color(image, color):
    return (image == color).all(axis=2)


def test_identity_frames_draw_only_small_points_even_with_long_names():
    first = _record([("first_long_socket_name", (-.5, 0, .25), (0, 0, 0)),
                     ("second_long_socket_name", (.5, 0, -.25), (0, 0, 0))])
    unnamed = _record([("a", (-.5, 0, .25), (5, 20, 40)),
                       ("b", (.5, 0, -.25), (0, 0, 90))])
    pixels = _render(first, ["attachments"])
    np.testing.assert_array_equal(pixels, _render(unnamed, ["attachments"]))
    active = pixels.any(axis=2)
    for frame in attachment_frames(first):
        x, y, _ = project(CAMERA, frame["position_m"])
        px, py = round(x - .5), round(y - .5)
        assert tuple(pixels[py, px]) == INK
        active[py-3:py+4, px-3:px+4] = False
    assert not active.any()


def test_label_and_facing_draw_only_requested_points_without_bulk_overlay(monkeypatch):
    from PIL import ImageDraw

    captions = []
    original = ImageDraw.ImageDraw.text

    def track(self, xy, text, *args, **kwargs):
        captions.append(text)
        return original(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", track)
    record = _record([("label_me", (-.5, 0, .4), (0, 0, 0)),
                      ("facing_me", (0, 0, -.4), (0, 0, 90)),
                      ("hidden_socket", (.85, 0, .65), (0, 0, 0))])
    frames = attachment_frames(record)
    assert frames[1]["front"] == approx([1, 0, 0])
    marks = _render(record, ["attachments"])
    annotated = _render(record, attachment_labels=["label_me"], attachment_facing="facing_me")
    assert captions == ["Front", "label_me"]
    assert not annotated[18:27, 114:123].any()
    assert _color(annotated[35:48, 34:91], INK).sum() > _color(marks[35:48, 34:91], INK).sum()
    green = _color(annotated, FRONT)
    y, x = np.nonzero(green)
    assert x.max() > 80
    assert x.min() >= 64
    assert 84 <= y.min() <= 89


def test_end_on_front_distinguishes_approaching_and_receding():
    toward = _record([("axis", (0, 0, 0), (0, 0, 0))])
    away = _record([("axis", (0, 0, 0), (0, 0, 180))])
    dot = _color(_render(toward, attachment_facing="axis"), FRONT)
    cross = _color(_render(away, attachment_facing="axis"), FRONT)
    assert dot[64, 64] and cross[64, 64]
    assert not dot[61, 61] and cross[61, 61]
    assert not np.array_equal(dot, cross)


def test_clipping_and_part_filter_apply_to_explicit_and_bulk_markers():
    record = _record([("kept", (-.4, 0, 0), (0, 0, 0)),
                      ("unselected", (.4, 0, 0), (0, 0, 0)),
                      ("behind", (0, -4, 0), (0, 0, 0)),
                      ("offscreen", (1.02, 0, 0), (0, 0, 0))])
    expected = _render(record, ["attachments"], parts=[0])
    actual = _render(record, ["attachments"], parts=[0, 2, 3],
                     attachment_labels=["unselected", "behind", "offscreen"], attachment_facing="offscreen")
    assert expected.any()
    np.testing.assert_array_equal(expected, actual)


def test_edge_facing_keeps_front_label_and_arrow_inside_cell(monkeypatch):
    from PIL import ImageDraw

    original = ImageDraw.ImageDraw.text

    def track(self, xy, text, *args, **kwargs):
        assert text == "Front"
        l, t, r, b = self.textbbox(xy, text, font=kwargs["font"])
        assert 0 < l < r < 128 and 0 < t < b < 128
        labels.append(text)
        return original(self, xy, text, *args, **kwargs)

    labels = []
    monkeypatch.setattr(ImageDraw.ImageDraw, "text", track)
    record = _record([("edge", (.98, 0, .98), (0, 0, 90))])
    annotated = _render(record, attachment_facing="edge")
    assert labels == ["Front"]
    _, green_x = np.nonzero(_color(annotated[:12, :, :], FRONT))
    assert green_x.min() <= 100 and green_x.max() >= 120
    assert tuple(annotated[1, 126]) == INK


def test_dense_labels_are_bounded_supported_and_deterministic(monkeypatch):
    from PIL import ImageDraw

    record = _record([(f"point_{n}", (.96, 0, .88), (0, 0, 0)) for n in range(32)])
    called = []
    original = ImageDraw.ImageDraw.text

    def track(self, xy, text, *args, **kw):
        called.append((text, self.textbbox(xy, text, *args, **{k: v for k, v in kw.items() if k == "font"})))
        return original(self, xy, text, *args, **kw)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", track)
    names = [f"point_{n}" for n in range(32)]
    first_image = Image.new("RGB", (128, 128))
    missing = paint(first_image, {**CAMERA, "attachment_labels": names}, BUNDLE, record, ["attachments"])
    first = np.asarray(first_image)
    assert 1 <= len(called) < len(names)
    assert missing == [name for name in names if name not in {row[0] for row in called}]
    used = []
    for text, (l, t, r, b) in called:
        assert text in names
        assert 0 < l < r < 128 and 0 < t < b < 128
        assert all(r <= x0 or l >= x1 or b <= y0 or t >= y1 for x0, y0, x1, y1 in used)
        used.append((l, t, r, b))
    np.testing.assert_array_equal(first, _render(record, ["attachments"], attachment_labels=names))


def test_long_exact_name_wraps_when_there_is_room(monkeypatch):
    from PIL import ImageDraw

    wrapped = []
    original = ImageDraw.ImageDraw.multiline_text

    def track(self, xy, text, *args, **kwargs):
        wrapped.append(text)
        return original(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "multiline_text", track)
    name = "shoulder_mount_left_for_secondary_attachment_point"
    record = _record([(name, (0, 0, 0), (0, 0, 0))])
    pixels = _render(record, attachment_labels=[name])
    assert len(wrapped) == 1 and "\n" in wrapped[0] and wrapped[0].replace("\n", "") == name
    assert _color(pixels, INK).sum() > 9
