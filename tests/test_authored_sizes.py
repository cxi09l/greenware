"""AUTHORED-WIDTHS: a ribbon is drawn at its authored widths.

A ribbon's profile gives its width at even steps from foot to tip, and the drawn blade runs straight from one
station to the next. Stations at even steps of its bend alone could miss a knot: a 400 mm ribbon with a
120 mm peak at its middle and a 30 degree bend was drawn at thirds, 80 mm at its widest. Every knot is now a
station, so the blade is drawn at its authored width at every knot, and never wider. Measured on the built
bundle, where UV0's V is each corner's share of the length."""
from __future__ import annotations

import numpy as np
import pytest

from engines.common import keep
from greenware.bundle.read import read_bundle
from greenware.draw.growing import DEFAULT_PROFILE
from greenware.matrix.corners import bundle_corners
from helpers.three_ways import sdk, three_ways

HEAD = "from greenware import Asset, ribbon\n\n\ndef build(p):\n    a = Asset('{name}')\n"

CASES = {
    # name: (length, width, profile, bend)
    "codex": (0.4, 0.12, (0.0, 1.0, 0.0), 30),
    "planter": (0.25, 0.05, None, 45),  # the default leaf profile on a planter-sized blade
    "lopsided": (0.3, 0.08, (0.2, 0.5, 1.0, 0.4), 75),
    "straight": (0.2, 0.06, (0.0, 1.0, 0.0), 0),
    "long": (1.2, 0.1, (0.1, 0.4, 0.9, 1.0, 0.7, 0.3, 0.0), 160),
}


def _program(workspace, name: str, length, width, profile, bend) -> str:
    shape = f"ribbon({length}, {width}, profile={list(profile) if profile else None}, bend={bend})"
    (workspace / "programs" / f"{name}.gw.py").write_text(
        HEAD.format(name=name) + f"    a.part({shape}, group='leaf', material='leaf')\n    return a\n", encoding="utf-8")
    return f"programs/{name}.gw.py"


@pytest.mark.parametrize("name", sorted(CASES))
def test_a_ribbon_is_drawn_at_its_authored_width_at_every_knot(workspace, name):
    length, width, profile, bend = CASES[name]
    built = sdk("build", program=_program(workspace, name, length, width, profile, bend))
    c = bundle_corners(read_bundle(workspace / built["bundle"]))
    share = c.uv[0][:, 1]
    knots = np.asarray(profile or DEFAULT_PROFILE, dtype=np.float64)
    drawn = []
    for k, s in enumerate(np.linspace(0.0, 1.0, len(knots))):
        at = c.position[np.abs(share - s) < 1e-6]
        assert len(at), (name, k, "no station at this knot")
        drawn.append(float(np.max(np.linalg.norm(at[:, None] - at[None], axis=2))))
    np.testing.assert_allclose(drawn, width * knots, atol=1e-6, err_msg=name)
    # and nowhere wider: between knots the blade runs straight from one authored width to the next
    widest = max(float(np.max(np.linalg.norm(c.position[np.abs(share - s) < 1e-9][:, None]
                                             - c.position[np.abs(share - s) < 1e-9][None], axis=2)))
                 for s in np.unique(share))
    assert widest <= width * knots.max() + 1e-6, (name, widest)


def test_a_values_range_covers_every_number_the_glb_stores(workspace):
    """The sidecar's range for a named value is taken from the 32-bit numbers the GLB holds:
    4000.0001 is stored as 4000.0, which lay outside the range [4000.0001,...] reported from the program's
    own numbers."""
    from greenware.bundle.read import read_level

    (workspace / "programs" / "ranged.gw.py").write_text(
        "from greenware import Asset, box\n\n\ndef build(p):\n    a = Asset('ranged')\n"
        "    a.part(box(0.1, 0.1, 0.1), group='a', material='wood', values={'heat': 4000.0001})\n"
        "    a.part(box(0.1, 0.1, 0.1), group='b', material='wood', at=(0.3, 0, 0), values={'heat': 4100.3})\n"
        "    return a\n", encoding="utf-8")
    built = sdk("build", program="programs/ranged.gw.py")
    bundle = read_bundle(workspace / built["bundle"])
    where = bundle.sidecar["values"]["heat"]
    lo, hi = where["range"]
    _, prims = read_level(workspace / built["bundle"] / "ranged.glb")
    stored = np.concatenate([p.uv_sets[where["set"]][:, "xy".index(where["channel"])] for p in prims])
    assert stored.dtype == np.float32
    assert lo == float(stored.min()) and hi == float(stored.max()), (lo, hi, stored.min(), stored.max())
    assert lo == 4000.0 and hi == float(np.float32(4100.3))



ROUND = {
    # name: (shape, radius)
    "codex": ("cylinder(2.0, 0.5)", 2.0),
    "planter": ("cylinder(0.15, 0.3)", 0.15),
    "planter-wide": ("cylinder(0.45, 0.3)", 0.45),  # just past the old 64 sides
    "widest-kept": ("cylinder(6.5, 0.2)", 6.5),  # just inside 256 sides
    "edge-kept": ("cylinder(6.63, 0.2)", 6.63),
    "tube": ("tube(0.6, 1.0)", 1.0),  # a tube's sides follow its radius as a cylinder's do
    "round-stem": ("stem(0.6, 0.8, sides='round')", 0.8),
}


def _round_program(workspace, name: str, shape: str) -> str:
    (workspace / "programs" / f"{name}.gw.py").write_text(
        f"from greenware import Asset, cylinder, stem, tube\n\n\ndef build(p):\n    a = Asset('{name}')\n"
        f"    a.part({shape}, group='bar', material='metal')\n    return a\n", encoding="utf-8")
    return f"programs/{name}.gw.py"


def _stray(workspace, built: dict, radius: float) -> tuple[float, int]:
    """(how far the foot's outline strays inside the true circle at most, its sides). The foot is at glTF's
    y = 0, around glTF's Y."""
    _, prims = read_bundle(workspace / built["bundle"]).levels[0]
    pos = np.concatenate([p.positions for p in prims]).astype(np.float64)
    out = np.hypot(pos[:, 0], pos[:, 2])
    ring = pos[(np.abs(pos[:, 1]) < 1e-6) & (out > radius / 2)]
    angle = np.arctan2(ring[:, 2], ring[:, 0])
    once = np.unique(np.round(angle, 9), return_index=True)[1]
    ring, angle = ring[once], angle[once]
    ring = ring[np.argsort(angle)]
    assert len(ring) >= 8, len(ring)
    np.testing.assert_allclose(np.hypot(ring[:, 0], ring[:, 2]), radius, rtol=1e-6)  # its corners are on it
    middles = (ring + np.roll(ring, -1, axis=0)) / 2
    return float(radius - np.hypot(middles[:, 0], middles[:, 2]).min()), len(ring)


@pytest.mark.parametrize("name", sorted(ROUND))
def test_a_round_outline_strays_at_most_half_a_millimetre(workspace, name):
    shape, radius = ROUND[name]
    built = sdk("build", program=_round_program(workspace, name, shape))
    stray, sides = _stray(workspace, built, radius)
    assert stray <= 0.0005 + 1e-7, (name, stray * 1000, sides)
    assert built["warnings"] == [], built["warnings"]


def test_past_the_promise_a_cylinder_is_drawn_with_256_sides_and_the_build_says_how_far_it_strays(workspace):
    """Past a radius of about 6.6 m, 256 sides cannot keep 0.5 mm: the outline is drawn with 256, and every way
    in warns which group strays and by how much."""
    built = three_ways("build", program=_round_program(workspace, "huge", "cylinder(8.0, 0.2)"))
    stray, sides = _stray(workspace, built, 8.0)
    assert sides == 256, sides
    assert 0.0005 < stray < 0.00061, stray * 1000  # 8 m (1 - cos(pi / 256)) = 0.602 mm
    (warning,) = built["warnings"]
    assert "bar" in warning and "0.6 mm" in warning and "256" in warning, warning
    keep("M0-11", {"huge.build-warning.json": built})




def test_just_past_the_promise_the_warning_bound_covers_the_measured_stray(workspace):
    built = sdk("build", program=_round_program(workspace, "edge", "cylinder(6.65, 0.2)"))
    stray, sides = _stray(workspace, built, 6.65)
    (warning,) = built["warnings"]
    bound = float(warning.split("up to ")[1].split(" mm")[0])
    assert sides == 256 and stray > 0.0005, (sides, stray * 1000)
    assert bound > 0.5 and bound >= stray * 1000, (bound, stray * 1000, warning)


def test_a_huge_radius_saturates_at_256_sides(workspace):
    from greenware.draw.kinds import sides_for

    assert sides_for(1e13) == 256 and sides_for(float("1e300")) == 256
    built = sdk("build", program=_round_program(workspace, "vast", "cylinder(1e13, 1.0)"))
    _, sides = _stray(workspace, built, 1e13)
    (warning,) = built["warnings"]
    assert sides == 256 and "256" in warning, (sides, warning)
