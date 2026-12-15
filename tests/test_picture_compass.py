"""World orientation is computed from the active camera, independently of the authored view label."""
import math

import numpy as np
import pytest
from PIL import Image

from greenware.view import compass, labelled
from greenware.view.camera import axes


def camera(eye, up=(0, 0, 1), width=384):
    return {"eye": eye, "target": (0, 0, 0), "up": up, "size": [width, width], "ortho_height": 2.0}


def caption(view):
    return compass._camera_text(view, *axes(view["eye"], view["target"], view["up"]))


@pytest.mark.parametrize(
    "eye,up,title,directions,face_color",
    [
        ((0, -1, 0), (0, 0, 1), "front", ("+X", "+Z"), compass.FILLS[1]),
        ((0, 1, 0), (0, 0, 1), "back", ("-X", "+Z"), compass.FILLS[1]),
        ((1, 0, 0), (0, 0, 1), "right", ("+Y", "+Z"), compass.FILLS[0]),
        ((-1, 0, 0), (0, 0, 1), "left", ("-Y", "+Z"), compass.FILLS[0]),
        ((0, 0, 1), (0, 1, 0), "top", ("+X", "+Y"), compass.FILLS[2]),
        ((0, 0, -1), (0, -1, 0), "bottom", ("+X", "-Y"), compass.FILLS[2]),
    ],
)
def test_cardinal_cube_matches_camera(eye, up, title, directions, face_color):
    view = camera(eye, up)
    heading, projection, description, *_ = caption(view)
    assert heading == "From " + title
    assert projection == "Ortho"
    assert description == f"Screen right {directions[0]}  ·  up {directions[1]}"
    cube = np.asarray(labelled._footer(view))[:48, :48]
    assert np.sum(np.all(cube == face_color, axis=2)) > 500
    assert all(not np.any(np.all(cube == other, axis=2)) for other in compass.FILLS if other != face_color)


def test_oblique_caption_uses_actual_pose_and_projection():
    yaw, elevation = np.radians([15, 12])
    outward = (math.sin(yaw)*math.cos(elevation), -math.cos(yaw)*math.cos(elevation), math.sin(elevation))
    view = camera(outward)
    view["label"] = "custom name saying left and below"
    del view["ortho_height"]
    view["fov_deg"] = 40
    title, projection, detail, *_ = caption(view)
    assert title == "From front-right" and projection == "Perspective"
    assert "-Y front" in detail and "15° to +X" in detail and "12° above (+Z)" in detail
    mirror = camera((-outward[0], -outward[1], -outward[2]))
    assert caption(mirror)[0] == "From back-left" and "12° below (-Z)" in caption(mirror)[2]


def test_rolled_front_view_and_camera_translation():
    view = camera((0, -3, 0), (1, 0, 1))
    _, _, detail, *_ = caption(view)
    assert "45°" in detail and "CCW" in detail
    moved = {**view, "eye": (5, 6, 8), "target": (5, 9, 8)}
    assert labelled._footer(moved).tobytes() == labelled._footer(view).tobytes()


@pytest.mark.parametrize("width", [64, 128, 384, 1024])
def test_new_compass_keeps_camera_pixels_and_the_measured_ruler(width):
    view = camera((1, -2, 1), width=width)
    original = Image.new("RGB", tuple(view["size"]), (130, 160, 185))
    plan = labelled.layout([view["size"]], ["Side detail"], "test", decorated=True)
    composed = labelled.compose([original], plan, [view])
    assert composed.crop(plan["rectangles"][0]).tobytes() == original.tobytes()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("greenware.view.compass.draw_compass", lambda *_: None)
        old = labelled._footer(view)
    new = labelled._footer(view)
    assert old.size == new.size == (width, labelled.FOOTER)
    assert new.crop((0, labelled.TRIAD_HEIGHT, width, labelled.FOOTER)).tobytes() == old.crop(
        (0, labelled.TRIAD_HEIGHT, width, labelled.FOOTER)
    ).tobytes()
    assert new.tobytes() != old.tobytes()

@pytest.mark.parametrize("width,projection", [(64, "P"), (64, "O"), (128, "P"), (128, "O")])
def test_compact_oblique_footer_prints_signed_angles_and_projection(monkeypatch, width, projection):
    from PIL import ImageDraw

    yaw, elevation = np.radians([15, 12])
    view = camera((math.sin(yaw)*math.cos(elevation), -math.cos(yaw)*math.cos(elevation),
                   math.sin(elevation)), width=width)
    if projection == "P":
        view.pop("ortho_height")
        view["fov_deg"] = 40

    printed = {}
    text = ImageDraw.ImageDraw.text

    def capture(draw, xy, label, **options):
        text(draw, xy, label, **options)
        if label in (f"-Y {projection}", "15°+X", "12°+Z"):
            printed[label] = draw.textbbox(xy, label, font=options["font"], anchor=options["anchor"])

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", capture)
    pixels = np.asarray(labelled._footer(view))
    assert set(printed) == {f"-Y {projection}", "15°+X", "12°+Z"}
    for left, top, right, bottom in printed.values():
        assert 0 <= left < right <= width and 0 <= top < bottom <= labelled.TRIAD_HEIGHT
        assert np.any(pixels[top:bottom, left:right] != labelled.BACKGROUND)


@pytest.mark.parametrize("width", [64, 128, 384])
@pytest.mark.parametrize("sign,turn", [(1, "CCW"), (-1, "CW")])
def test_rendered_oblique_roll_is_signed_and_keeps_heading_and_elevation(monkeypatch, width, sign, turn):
    from PIL import ImageDraw

    view = camera((1, -2, 1), width=width)
    right, up, _ = axes(view["eye"], view["target"], view["up"])
    angle = math.radians(25)
    view["up"] = up * math.cos(angle) + sign * right * math.sin(angle)
    printed = []
    text = ImageDraw.ImageDraw.text

    def capture(draw, xy, label, **options):
        text(draw, xy, label, **options)
        if label.startswith(("+Z ", "-Y ", "From ", "27°", "24°")):
            printed.append((label, draw.textbbox(xy, label, font=options["font"], anchor=options["anchor"])))

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", capture)
    pixels = np.asarray(labelled._footer(view))
    labels = [label for label, _ in printed]
    assert any("27°" in label for label in labels)
    assert any("24°" in label for label in labels)
    assert any(f"25° {turn}" in label for label in labels)
    assert any("Ortho" in label or label == "-Y O" for label in labels)
    for label, (left, top, right, bottom) in printed:
        assert 0 <= left < right <= width and 0 <= top < bottom <= labelled.TRIAD_HEIGHT
        if f"25° {turn}" in label:
            cube_edge = 32 if width < 120 else 48
            assert left >= cube_edge or top >= cube_edge
        assert np.any(pixels[top:bottom, left:right] != labelled.BACKGROUND)
