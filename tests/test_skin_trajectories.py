"""Touching panels share rest positions but follow different bones."""
from pathlib import Path

import numpy as np
import pytest

from greenware.bundle.read import read_bundle
from greenware.matrix.skin import compare_skin, reference
from helpers.three_ways import sdk
from test_skin_compare import _receipt

PANELS = Path(__file__).resolve().parent / "fixtures" / "panels.gw.py"


@pytest.fixture
def panels(workspace):
    return read_bundle(workspace / sdk("build", program=str(PANELS))["bundle"])


def test_coincident_vertices_can_move_apart(panels):
    bad, checks = compare_skin("three", _receipt(panels), panels)
    assert bad == []
    assert max(checks["pose_worst_mm"].values()) < 1e-6


def test_every_distinct_motion_must_survive(panels):
    ref = reference(panels)
    # Give every copy of a shared rest position the last panel's motion.
    last = {tuple(point): i for i, point in enumerate(ref["rest"])}
    order = [last[tuple(point)] for point in ref["rest"]]
    poses = {t: positions[order] for t, positions in ref["poses"].items()}
    bad, _ = compare_skin("three", _receipt(panels, poses=poses), panels)
    assert any("trajectory" in message for message in bad), bad


def test_one_correspondence_must_hold_for_the_entire_clip(panels):
    ref = reference(panels)
    poses = {t: positions.copy() for t, positions in ref["poses"].items()}
    # At just one sample, swap two coincident rest vertices with different motions.
    t = 5.0
    for i, p in enumerate(ref["rest"]):
        same_rest = np.all(ref["rest"] == p, axis=1)
        apart = np.linalg.norm(poses[t] - poses[t][i], axis=1) > 0.01
        if (same_rest & apart).any():
            j = np.flatnonzero(same_rest & apart)[0]
            poses[t][[i, j]] = poses[t][[j, i]]
            break
    else:
        pytest.fail("panels must separate at the shared edge")
    bad, _ = compare_skin("three", _receipt(panels, poses=poses), panels)
    assert any("more than 0.5 mm" in message for message in bad), bad
