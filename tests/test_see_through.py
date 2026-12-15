"""M1-55: the sheets draw a see-through material see-through, as the engines do."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from helpers.three_ways import sdk

PROGRAM = '''from greenware import Asset, box

PARAMS = {{"first": "core", "mode": "{mode}"}}


def build(p):
    a = Asset("panes")
    a.material("red", base_color=(0.85, 0.05, 0.05, 1.0), roughness=0.8)
    a.material("blue", base_color=(0.05, 0.05, 0.85, 1.0), roughness=0.8)
    a.material("glass", base_color=(0.8, 0.9, 1.0, 0.25), roughness=0.6, alpha_mode=p.mode)
    core = lambda: a.part(box(0.2, 0.2, 0.2, at=(0, 0, 0.3)), group="core", material="red")
    shell = lambda: a.part(box(0.6, 0.6, 0.6, at=(0, 0, 0.3)), group="shell", material="glass")
    front = lambda: a.part(box(0.1, 0.02, 0.1, at=(0.2, -0.4, 0.5)), group="front", material="blue")
    for part in ((core, shell, front) if p.first == "core" else (front, shell, core)):
        part()
    return a
'''
VIEW = {"eye": [0, -3, 0.3], "target": [0, 0, 0.3], "ortho_height": 0.8, "size": [160, 160]}


@pytest.fixture(params=["cpu", "gpu"])
def device(request):
    return request.param


def _picture(tmp_path, monkeypatch, device, **params) -> np.ndarray:
    monkeypatch.chdir(tmp_path)
    Path("panes.gw.py").write_text(PROGRAM.format(mode="BLEND"), encoding="utf-8")
    built = sdk("build", program="panes.gw.py", params=params or None)
    assert "error" not in built, built
    drawn = sdk("picture", bundle=built["bundle"], views=[VIEW], device=device, each=True)
    assert "error" not in drawn, drawn
    folder = Path(drawn["folder"])
    with Image.open(folder / drawn["views"][0]["file"]) as image:
        return np.asarray(image.convert("RGB")).astype(int)


def _at(image: np.ndarray, x: float, z: float) -> np.ndarray:
    """The colour at a place on the asset's front plane, in metres: the view is 0.8 m high, centred on (0, 0.3)."""
    h, w = image.shape[:2]
    return image[round(h * (0.5 - (z - 0.3) / 0.8)), round(w * (0.5 + x / 0.8))]


def test_what_is_behind_glass_shows_through_it(tmp_path, monkeypatch, device):
    image = _picture(tmp_path, monkeypatch, device)
    core, glass, outside = _at(image, 0, 0.3), _at(image, 0, 0.55), _at(image, 0.37, 0.3)
    assert core[0] > core[2] + 40, f"the red box does not show through the glass: {core}"
    assert abs(core - glass).max() > 40, "the glass looks the same over the box as beside it"
    # The glass is there: it changes both what is behind it and the empty background.
    assert abs(glass - outside).max() > 5, f"the glass does not show at all: {glass} {outside}"


def test_a_solid_part_in_front_of_glass_is_not_tinted(tmp_path, monkeypatch, device):
    blue = _at(_picture(tmp_path, monkeypatch, device), 0.2, 0.5)
    assert blue[2] > blue[0] + 60 and blue[2] > blue[1] + 60, blue


def test_the_order_parts_are_declared_in_does_not_change_the_picture(tmp_path, monkeypatch):
    one = _picture(tmp_path, monkeypatch, "cpu")
    two = _picture(tmp_path, monkeypatch, "cpu", first="front")
    assert abs(one - two).max() <= 1


def test_an_opaque_material_with_the_same_colour_still_hides(tmp_path, monkeypatch, device):
    image = _picture(tmp_path, monkeypatch, device, mode="OPAQUE")
    assert abs(_at(image, 0, 0.3) - _at(image, 0, 0.45)).max() <= 12, "an opaque box shows what is inside it"


def test_the_sheet_shows_it_too_and_the_value_map_stays_solid(tmp_path, monkeypatch):
    _picture(tmp_path, monkeypatch, "cpu")
    with Image.open("out/panes/values.png") as values:
        see_through = np.asarray(values.convert("RGB")).astype(int)
    with Image.open("out/panes/sheet.png") as sheet:
        pixels = np.asarray(sheet.convert("RGB")).astype(int)
        red = (pixels[..., 0] > pixels[..., 1] + 30) & (pixels[..., 0] > pixels[..., 2] + 30)
        assert red.sum() > 500, "no red shows anywhere on the sheet"
    _picture(tmp_path, monkeypatch, "cpu", mode="OPAQUE")
    with Image.open("out/panes/values.png") as values:
        solid = np.asarray(values.convert("RGB")).astype(int)
    assert see_through.shape == solid.shape and abs(see_through - solid).max() <= 1


PANES = '''from greenware import Asset, box


def build(p):
    a = Asset("panes")
    a.material("green", base_color=(0.0, 0.9, 0.0, 0.5), roughness=0.8, alpha_mode="BLEND")
    a.material("blue", base_color=(0.0, 0.0, 0.9, 0.5), roughness=0.8, alpha_mode="BLEND")
    a.part(box(0.4, 0.01, 0.4, at=(0, -0.2, 0.3)), group="near", material="green")
    a.part(box(0.4, 0.01, 0.4, at=(0, 0.2, 0.3)), group="far", material="blue")
    if FAR:  # the green material is also a long way behind, which says nothing of the pane in front
        a.part(box(0.1, 0.1, 0.1, at=(5, 30, 0.3)), group="off", material="green")
    return a
'''


def test_each_pane_is_drawn_in_its_own_place_whatever_shares_its_material(tmp_path, monkeypatch, device):
    seen = {}
    monkeypatch.chdir(tmp_path)
    for far in (False, True):
        Path("panes.gw.py").write_text(PANES.replace("FAR", str(far)), encoding="utf-8")
        built = sdk("build", program="panes.gw.py")
        drawn = sdk("picture", bundle=built["bundle"], views=[VIEW], device=device, each=True)
        with Image.open(Path(drawn["folder"]) / drawn["views"][0]["file"]) as image:
            seen[far] = _at(np.asarray(image.convert("RGB")).astype(int), 0, 0.3)
    assert seen[False][1] > seen[False][2], f"the pane in front is green: {seen}"
    assert abs(seen[True] - seen[False]).max() <= 2, seen
