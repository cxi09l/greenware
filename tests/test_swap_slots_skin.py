"""Named skin rules must survive an outfit change, including coincident garments."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest

from greenware.bundle.read import read_bundle
from helpers.three_ways import sdk


def _outfit(workspace, rules):
    name = "programs/skier.gw.py"
    fixture = Path(__file__).parent / "fixtures/slots/skier.gw.py"
    source = fixture.read_text(encoding="utf-8").replace("    return a", rules + "    return a")
    (workspace / name).write_text(source, encoding="utf-8")
    result = sdk("build", program=name)
    assert "error" not in result, result
    bundle = read_bundle(workspace / result["bundle"])
    return bundle.sidecar["skeleton"]["weights"], bundle.levels[0][1]


def test_a_rigid_slot_uses_the_requested_bone_and_records_it(workspace):
    notes, prims = _outfit(workspace, '    a.skin("jacket_b", rigid=spine)\n')
    assert notes["groups"] == {"jacket_b": {"rule": "rigid", "bone": "spine"}}
    (coat,) = [p for p in prims if p.swap_slot == "jacket_b"]
    assert np.all(coat.joints[:, 0] == 1)
    assert np.all(coat.weights[:, 0] == 1)


@pytest.mark.skipif(importlib.util.find_spec("igl") is None, reason="smooth skin needs the skin extra")
def test_coincident_layers_are_solved_separately_and_counted_once(workspace):
    rules = '    a.skin(["torso", "jacket_a_body"], smooth=True)\n'
    base, original = _outfit(workspace, rules)
    # Copy the exact torso surface into two alternative slots. Joining coincident vertices
    # across these layers would undercount the pieces and let one garment affect the others.
    copies = "".join(
        f'    a.part(tube(0.30 * s, radius=(0.09 * s, 0.08 * s)), group="{g}", material="jacket", on=spine)\n'
        f'    a.slot("{g}", groups=["{g}"])\n    a.skin("{g}", smooth=True)\n'
        for g in ("outer", "lining")
    )
    worn, changed = _outfit(workspace, rules + copies)
    assert worn["smooth"]["pieces"] == base["smooth"]["pieces"] + 2
    assert set(worn["groups"]) == {"torso", "jacket_a_body", "outer", "lining"}
    for p, q in zip(original, changed[:len(original)], strict=True):
        assert p.swap_slot == q.swap_slot
        np.testing.assert_array_equal(p.joints, q.joints)
        np.testing.assert_array_equal(p.weights, q.weights)
    for g in ("outer", "lining"):
        assert g in worn["smooth"]["joint_planes_parts"]
        assert len(worn["smooth"]["joint_planes_parts"][g]) == 1
