"""The default and custom picture sheets, with their portable replay files."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import greenware
from helpers.three_ways import three_ways


PROGRAM = """from greenware import Asset, box

def build(p):
    a = Asset("grids")
    a.material("brick", base_color="#A33A2B")
    a.material("mint", base_color="#19A77F")
    a.part(box(.8, .4, 1.0), group="brick", material="brick", at=(-.6, 0, .5))
    a.part(box(.6, .35, .6), group="mint", material="mint", at=(.7, 0, .3))
    return a
"""


@pytest.fixture
def bundle(workspace):
    return greenware.build(program="programs/grids.gw.py", text=PROGRAM).bundle


def read_cameras(picture):
    return json.loads(Path(picture.cameras).read_text(encoding="utf-8"))


@pytest.mark.parametrize("kind,grid,count", [("orbit", [3, 3], 8), ("sides", [2, 3], 6), ("parts", [1, 2], 2)])
def test_each_default_grid_replays_every_pixel(bundle, kind, grid, count):
    drawn = greenware.picture(bundle, kind=kind, size=72, device="cpu", name=kind)
    record = read_cameras(drawn)
    assert record["greenware"] == "cameras-3"
    assert record["layout"]["kind"] == kind
    assert record["layout"]["grid"] == grid
    assert len(drawn.views) == count
    assert all(view["size"] == [72, 72] for view in drawn.views)
    if kind == "orbit":
        names = ("Front", "Front right", "Right", "Back right", "Back", "Back left", "Left", "Front left")
        assert [view["label"] for view in drawn.views] == [f"{name} · {n * 45}°" for n, name in enumerate(names)]
        for n, view in enumerate(drawn.views):
            dx, dy, dz = np.subtract(view["eye"], view["target"])
            assert math.degrees(math.atan2(dz, math.hypot(dx, dy))) == pytest.approx(25, abs=0.001)
            assert math.degrees(math.atan2(dx, -dy)) % 360 == pytest.approx(n * 45, abs=0.001)
    if kind == "sides":
        assert [v["label"] for v in drawn.views] == ["Front", "Right", "Back", "Left", "Top", "Bottom"]
        assert all("ortho_height" in v for v in drawn.views)
    if kind == "parts":
        assert record["layout"]["parts"] == ["brick", "mint"]
        assert [v["label"] for v in drawn.views] == ["brick", "mint"]

    original = Path(drawn.pictures[0]).read_bytes()
    for follow in (True, False):
        replay = greenware.picture(bundle, cameras=drawn.cameras, device="cpu", follow=follow, name=kind)
        assert read_cameras(replay)["layout"] == record["layout"]
        assert replay.views == drawn.views
        assert Path(replay.pictures[0]).read_bytes() == original


def test_per_cell_overrides_on_a_caller_grid_cross_routes(bundle):
    reply = three_ways(
        "picture", bundle=bundle, kind="parts", parts=["mint", "brick"],
        grid=[2, 1], views=[{"label": "Lồng_2", "size": [90, 78]},
                           {"eye": [-2, -3, 1], "target": [-.6, 0, .5], "fov_deg": 55}],
        device="cpu", size=72, name="grid",
    )
    assert "error" not in reply, reply
    first, second = reply["views"]
    assert first["label"] == "Lồng_2" and "ortho_height" in first
    assert second["label"] == "brick" and second["fov_deg"] == 55
    assert second["rectangle"][0] == first["rectangle"][0]
    assert second["rectangle"][1] > first["rectangle"][3]
    saved = json.loads(Path(reply["cameras"]).read_text(encoding="utf-8"))
    assert saved["layout"]["grid"] == [2, 1] and saved["layout"]["parts"] == ["mint", "brick"]


def test_reported_largest_size_fits_the_requested_grid(bundle):
    opts = dict(bundle=bundle, kind="orbit", grid=[2, 4], device="cpu", name="cap")
    with pytest.raises(greenware.GreenwareError) as refused:
        greenware.picture(**opts, size=1024)
    match = re.search(r"largest square size .* is (\d+) px", refused.value.next)
    assert match, refused.value.next
    largest = int(match.group(1))
    with pytest.raises(greenware.GreenwareError, match="sheet"):
        greenware.picture(**opts, size=largest + 1)
    drawn = greenware.picture(**opts, size=largest)
    assert drawn.sheet_size[0] * drawn.sheet_size[1] <= 2_400_000


def ruler_pixels(footer, y):
    """The contiguous calibrated ruler to the right of its label."""
    pixels = np.flatnonzero((footer[y] == [245, 248, 249]).all(axis=1))
    return np.split(pixels, np.flatnonzero(np.diff(pixels) > 1) + 1)[-1]


def test_scale_and_axes_live_outside_the_asset_viewport():
    from greenware.view import labelled

    camera = {"eye": [0, -5, 0], "target": [0, 0, 0], "up": [0, 0, 1],
              "size": [128, 100], "ortho_height": 2.0}
    plan = labelled.layout([camera["size"]], ["Front"], "picture", decorated=True)
    image = Image.new("RGB", (128, 100), (91, 102, 114))
    decorated = labelled.compose([image], plan, [camera])
    rect = plan["rectangles"][0]
    assert decorated.crop(rect).tobytes() == image.tobytes()
    x, y = rect[0], rect[3] + 6 + labelled.LINE
    footer = decorated.crop((x, y, x + image.width, y + labelled.FOOTER))
    pixels = np.asarray(footer)
    bar = ruler_pixels(pixels, labelled.FOOTER - 7)
    assert int(bar[-1] - bar[0]) == 50  # 100 pixels / 2 metres


def test_an_old_cameras_file_is_refused(bundle):
    picture = greenware.picture(bundle, kind="sides", size=72, device="cpu", name="new")
    current = read_cameras(picture)
    current.pop("layout")
    old = Path(picture.cameras).with_name("old.cameras.json")
    old.write_text(json.dumps(current), encoding="utf-8")
    with pytest.raises(greenware.GreenwareError, match="lacks layout") as refused:
        greenware.picture(bundle, cameras=str(old), follow=False, device="cpu", name="old")
    assert refused.value.code == "BAD_CAMERAS"

    current["greenware"] = "cameras-1"
    old.write_text(json.dumps(current), encoding="utf-8")
    with pytest.raises(greenware.GreenwareError, match="in the format cameras-1"):
        greenware.picture(bundle, cameras=str(old), follow=False, device="cpu", name="old")


@pytest.mark.parametrize("field,value", [
    ("kind", "spheres"), ("grid", [2, 9]), ("grid", [1, 2]),
    ("parts", ["brick"]), ("overlays", ["wire"]), ("overlays", ["attachments", "attachments"]),
    ("decorated", False), ("decorated", 1),
])
def test_a_saved_layout_rejects_bad_settings_before_drawing(field, value):
    from greenware.ops.picture import _checked_layout

    layout = {"kind": "sides", "grid": [2, 3], "parts": [], "overlays": [], "decorated": True}
    _checked_layout(layout, 6)
    with pytest.raises(greenware.GreenwareError) as refused:
        _checked_layout({**layout, field: value}, 6)
    assert refused.value.code == "BAD_CAMERAS"
    with pytest.raises(greenware.GreenwareError):
        _checked_layout({k: v for k, v in layout.items() if k != field}, 6)
    with pytest.raises(greenware.GreenwareError):
        _checked_layout(None, 6)


def test_a_flat_sheet_is_reported_before_any_picture_is_published(bundle, monkeypatch):
    from greenware.view import pictures

    def flat(_, *, views, **kwargs):
        return {"views": [{"size": view["size"], "near": 0.1, "far": 10.0, "nearest": None,
                           "rgb": bytes((100, 100, 100)) * math.prod(view["size"])}
                          for view in views]}

    monkeypatch.setattr(pictures, "draw_views", flat)
    with pytest.raises(greenware.GreenwareError, match="flat colour") as error:
        greenware.picture(bundle, kind="sides", size=72, name="flat")
    assert error.value.code == "BAD_PICTURE"
    assert not (Path(bundle) / "pictures" / "flat.png").exists()


def test_view_recovery_obeys_the_grid_and_annotated_cap():
    from greenware.ops.table import _views_fit
    from greenware.view.asks import Places

    view = {"eye": [0, -4, 1], "target": [0, 0, 1]}
    assert _views_fit([view], Places(), {"size": 1024}, "box")
    assert not _views_fit([view], Places(), {"size": 1024, "grid": [3, 1]}, "box")
    assert not _views_fit([view] * 2, Places(), {"grid": [1, 1]}, "box")
    assert _views_fit([view] * 2, Places(), {"grid": [2, 1]}, "box")
    assert _views_fit([view], Places(bounds=(np.zeros(3), np.ones(3))), {"kind": "orbit"}, "box")


@pytest.mark.parametrize("height,metres", [(80, 20), (64, 20), (32, 10), (5, 1), (0.02, 0.005), (1400, 200), (2.4, 1)])
def test_orthographic_scale_stays_inside_a_small_cell(height, metres):
    from greenware.view import labelled

    view = {"eye": [0, -5, 0], "target": [0, 0, 0], "up": [0, 0, 1],
            "size": [64, 64], "ortho_height": height}
    length, pixels = labelled._scale(view)
    assert length == pytest.approx(metres)
    assert abs(pixels - metres * 64 / height) <= 0.5
    caption = labelled._scale_label(length)
    left, _, right, _ = labelled.face_for(caption).getbbox(caption, anchor="rm", stroke_width=1)
    caption_anchor = 64 - 10 - pixels
    assert 0 <= caption_anchor + left < caption_anchor + right < 64
    footer = np.asarray(labelled._footer(view))
    bar = ruler_pixels(footer, labelled.FOOTER - 7)
    assert bar[0] >= 6 and bar[-1] == 58
    assert int(bar[-1] - bar[0]) == pixels


def test_invalid_grid_text_recommends_the_matching_preset_grid(bundle):
    from test_next_steps import followed

    reply = greenware.picture
    with pytest.raises(greenware.GreenwareError) as refused:
        reply(bundle, kind="orbit", grid="1,2", size=72, device="cpu")
    grid = followed(refused.value.next, "grid")
    assert grid == [3, 3]
    assert reply(bundle, kind="orbit", grid=grid, size=72, device="cpu").layout["grid"] == grid


@pytest.mark.parametrize("height", [1e-6, 1.5e-6, 2e-6, 3e-6])
def test_very_narrow_microscope_views_keep_a_calibrated_ruler(height):
    from greenware.view import labelled

    view = {"eye": [0, -5, 0], "target": [0, 0, 0], "up": [0, 0, 1],
            "size": [64, 1024], "ortho_height": height}
    metres, pixels = labelled._scale(view)
    caption = labelled._scale_label(metres)
    assert caption.endswith(" nm")
    assert pixels >= 8 and abs(pixels - metres * 1024 / height) <= 0.5
    stacked = not labelled._caption_fits(caption, 64, pixels)
    if stacked:
        left, _, right, _ = labelled._stacked_font().getbbox(caption, anchor="mm", stroke_width=1)
        anchor = 32
    else:
        left, _, right, _ = labelled.face_for(caption).getbbox(caption, anchor="rm", stroke_width=1)
        anchor = 64 - 10 - pixels
    assert 0 <= anchor + left < anchor + right < 64
    ruler = ruler_pixels(np.asarray(labelled._footer(view)), labelled.FOOTER - (4 if stacked else 7))
    assert int(ruler[-1] - ruler[0]) == pixels
