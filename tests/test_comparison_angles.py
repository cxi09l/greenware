"""A comparison should reveal changing structure even under a bright canopy."""
import numpy as np

from greenware.ops.extremes import _most_visible


def test_a_bright_roof_does_not_hide_a_wider_seat_and_moved_supports():
    def views(width):
        front = np.full((24, 24, 3), 120, dtype=np.uint8)
        top = front.copy()
        # A dark seat and two posts below an awning.
        front[3:5, 2:2+width] = 105
        front[17:20, 2:2+width] = 75
        front[5:22, 3:5] = 93
        front[5:22, width-1:width+1] = 93
        top[8:16, 2:2+width] = 255
        return dict(front=front, top=top)

    pictures = {0: views(12), 1: views(8), 2: views(17)}
    assert _most_visible([1, 0, 2], pictures, ["front", "top"]) == "front"


def test_interior_only_changes_can_choose_a_side_view():
    front = np.zeros((16, 16, 3), dtype=np.uint8)
    front[1:15, 1:15] = 100
    side = front.copy()
    side[6:9, 2:4] = [120, 150, 150]
    frames = {0: dict(front=front, right=front), 1: dict(front=front, right=side)}
    assert _most_visible([0, 1], frames, ["front", "right"]) == "right"
