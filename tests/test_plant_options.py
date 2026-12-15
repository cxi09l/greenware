"""M1-08: plant-specific defaults become opt-in, draw-call counts, and flush-face diagnostics.

`dry` is a program's own value, not Greenware's; `phase` and `kind` are emitted only when the asset
declares `behaviour("wind")`; `wind.png` is drawn when the asset declares
wind or a caller asks for it; the 1.2 m strip cover is measured for a cover target or a full measure;
each level reports draw_calls; and coplanar co-oriented flush faces are flagged in `measure`."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from greenware.bundle.read import read_bundle
from greenware.bundle.values import GREENWARE_VALUES
from greenware.draw.merge import GOLDEN
from helpers.three_ways import sdk, three_ways


def _pictures(report) -> set[str]:
    return {Path(p).name for p in report["pictures"]}


def test_dry_is_a_programs_own_value(workspace):
    assert "dry" not in GREENWARE_VALUES
    r = sdk("build", program="programs/bush.gw.py")
    values = sdk("measure", bundle=r["bundle"])["levels"][0]["values"]
    assert "dry" in values and values["dry"][1] > 0  # the program's value is still stored
    sidecar = json.loads((workspace / r["bundle"] / "bush.gw.json").read_text(encoding="utf-8"))
    order = sorted(sidecar["values"], key=lambda n: (sidecar["values"][n]["set"], sidecar["values"][n]["channel"]))
    assert order == ["part", "dry"], "a program's values come after Greenware's own"


def test_phase_and_kind_emitted_only_when_wind_behaviour_declared(workspace):
    """Characters and rigid pipes using tube() must not carry plant wind channels."""
    for prog in ("character.gw.py", "figure.gw.py", "plant.gw.py", "bush.gw.py", "box.gw.py"):
        r = sdk("build", program=f"programs/{prog}")
        vals = set(r["measures"]["levels"][0]["values"])
        assert "phase" not in vals and "kind" not in vals, (prog, vals)

    # A rigid pipe using tube() gets all 5 user value slots clean (part + 5 user values = 6).
    (workspace / "programs" / "pipe.gw.py").write_text(
        "from greenware import Asset, tube\n\n"
        "def build(p):\n"
        "    a = Asset('pipe')\n"
        "    a.part(tube(0.5, 0.04, bend=30), group='pipe', material='metal',\n"
        "           values={'a': 1.0, 'b': 2.0, 'c': 3.0, 'd': 4.0, 'e': 5.0})\n"
        "    return a\n",
        encoding="utf-8",
    )
    pipe = three_ways("build", program="programs/pipe.gw.py")
    assert set(pipe["measures"]["levels"][0]["values"]) == {"part", "a", "b", "c", "d", "e"}


def test_wind_strip_only_for_an_asset_that_declares_wind_or_on_request(workspace):
    box = three_ways("build", program="programs/box.gw.py")
    assert _pictures(box) == {"sheet.png", "values.png"}
    assert not (workspace / box["bundle"] / "wind.png").exists()
    bush = sdk("build", program="programs/bush.gw.py")  # growing parts, but no wind declared
    assert "wind.png" not in _pictures(bush)
    asked = three_ways("sheet", bundle=box["bundle"], wind=True)
    assert _pictures(asked) == {"wind.png"}
    tree = sdk("build", program="programs/mallotus.gw.py")  # declares wind
    assert "wind.png" in _pictures(tree)


def test_the_wind_beat_follows_place_so_a_tree_sways_unevenly_but_never_comes_apart(workspace):
    """A vertex's beat is its root's plus a gust running along the wind (+X), a quarter
    turn per metre of rest position; parts that touch move together where they meet."""
    tree = sdk("build", program="programs/mallotus.gw.py")
    bundle = read_bundle(workspace / tree["bundle"])
    phase = bundle.sidecar["values"]["phase"]
    for prim in bundle.levels[0][1]:
        beat = prim.uv_sets[phase["set"]][:, "xy".index(phase["channel"])]
        x = prim.positions[:, 0]  # glTF's x is the program's x, the wind's way
        # One trunk, part 0: every vertex's beat is part 0's, less a quarter turn a metre downwind.
        assert np.abs(beat - ((0 * GOLDEN) % 1.0 - 0.25 * x)).max() < 1e-5, prim.material
    crown = np.concatenate([p.positions[:, 0] for p in bundle.levels[0][1]])
    assert 0.25 * float(np.ptp(crown)) > 0.3, "the crown's sides should sway well apart"
    # The sidecar's range spans every level; a far level's widened parts reach a little further.
    every = np.concatenate([p.positions[:, 0] for _, prims in bundle.levels for p in prims])
    lo, hi = phase["range"]
    assert hi - lo == pytest.approx(0.25 * float(np.ptp(every)), abs=1e-5)


def test_strip_cover_only_for_a_cover_target_or_a_full_measure(workspace):
    box = sdk("build", program="programs/box.gw.py")
    assert all("cover" not in level for level in box["measures"]["levels"])
    full = sdk("measure", bundle=box["bundle"], detail="full")
    assert full["levels"][0]["cover"]["strip_width_m"] == 1.2
    tree = sdk("build", program="programs/mallotus.gw.py")  # cover_by_band=0.10
    far = tree["measures"]["levels"][1]["cover"]
    assert set(far) >= {"against_level_0"} and "fractions" not in far and "linear_runs" not in far
    assert [t["name"] for t in tree["measures"]["targets"]].count("cover_by_band") == len(tree["levels"]) - 1


def test_flush_faces_detects_z_fighting_and_ignores_valid_touching_solids(workspace):
    # Two co-oriented overlapping boxes share a front face at y=-0.10 (z-fighting risk).
    (workspace / "programs" / "zfight.gw.py").write_text(
        "from greenware import Asset, box\n\n"
        "def build(p):\n"
        "    a = Asset('zfight')\n"
        "    a.part(box(0.6, 0.2, 0.4, at=(0, 0, 0.2)), group='wall', material='plaster')\n"
        "    a.part(box(0.2, 0.05, 0.2, at=(0, -0.075, 0.2)), group='plaque', material='metal')\n"
        "    return a\n",
        encoding="utf-8",
    )
    bad = three_ways("build", program="programs/zfight.gw.py")
    ff = bad["measures"]["levels"][0].get("flush_faces", [])
    assert len(ff) == 1
    assert ff[0]["parts"] == [0, 1] and ff[0]["groups"] == ["wall", "plaque"]
    assert ff[0]["area_m2"] == pytest.approx(0.04, abs=1e-4)
    assert ff[0]["normal"] == [0.0, -1.0, 0.0]

    # Moving the plaque forward by 2 mm resolves z-fighting cleanly; stacked touching faces are ignored.
    (workspace / "programs" / "clean_touch.gw.py").write_text(
        "from greenware import Asset, box\n\n"
        "def build(p):\n"
        "    a = Asset('clean_touch')\n"
        "    a.part(box(0.6, 0.2, 0.4, at=(0, 0, 0.2)), group='wall', material='plaster')\n"
        "    a.part(box(0.2, 0.05, 0.2, at=(0, -0.125, 0.2)), group='plaque', material='metal')\n"
        "    return a\n",
        encoding="utf-8",
    )
    good = sdk("build", program="programs/clean_touch.gw.py")
    assert "flush_faces" not in good["measures"]["levels"][0]
