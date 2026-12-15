"""The painted crate's two picture checks (tests/engines/picture_checks.py), on small made-up pictures."""
from __future__ import annotations

import numpy as np

from engines.picture_checks import map_honoured, mask_honoured

GRAY = (90, 97, 107)


def _picture(back=(40, 100, 230), front=(5, 30, 90), background=GRAY) -> np.ndarray:
    img = np.zeros((512, 512, 3), dtype=np.uint8)
    img[:] = background
    img[95:123, 245:301] = back  # the top face's back blue quadrant
    img[150:187, 200:241] = front  # its front blue quadrant
    return img


def _emblem(img: np.ndarray, *, mask_used: bool) -> np.ndarray:
    if not mask_used:  # where alpha is 0 the texture is black: a square around the frame and in its hole
        img[338:402, 288:352] = (0, 0, 0)
    img[350:391, 300:341] = (240, 205, 35)
    hole = img[362:379, 312:329]
    hole[:] = (0, 0, 0) if not mask_used else GRAY
    return img


def test_map_check_passes_when_the_two_blue_quadrants_differ():
    got = map_honoured(_picture())
    assert got["ok"] and got["placed"] == 1.0 and got["blue_pair_apart"] > 0.5, got


def test_map_check_fails_when_both_quadrants_look_alike():
    # The map ignored: one material, lit alike.
    got = map_honoured(_picture(front=(40, 100, 230)))
    assert not got["ok"] and got["blue_pair_apart"] == 0.0, got
    # A small difference, under 10 %, is not enough either.
    assert not map_honoured(_picture(front=(38, 95, 220)))["ok"]


def test_map_check_fails_when_the_quadrants_are_not_where_it_reads():
    assert map_honoured(_picture(front=(200, 30, 30)))["placed"] < 0.9
    assert not map_honoured(_picture(front=(200, 30, 30)))["ok"]


def test_map_check_fails_when_one_quadrant_varies_as_much_as_the_pair():
    img = _picture()
    img[95:123, 273:301] = (20, 60, 150)  # half the back quadrant darker: shading, not the map
    got = map_honoured(img)
    assert not got["ok"] and got["ratio"] < 2, got


def test_mask_check_passes_when_the_mask_is_used():
    got = mask_honoured(_emblem(_picture(), mask_used=True))
    assert got["ok"] and got["hole_black"] == 0.0 and got["band_black"] == 0.0, got


def test_mask_check_fails_when_the_mask_is_ignored():
    got = mask_honoured(_emblem(_picture(), mask_used=False))
    assert not got["ok"] and got["hole_black"] > 0.9 and got["band_black"] > 0.5, got


def test_mask_check_says_it_cannot_tell_on_a_black_background():
    got = mask_honoured(_emblem(_picture(background=(2, 1, 0)), mask_used=True))
    assert not got["ok"] and "cannot tell" in got["reason"], got


def test_mask_check_fails_without_a_frame():
    assert not mask_honoured(_picture())["ok"]
