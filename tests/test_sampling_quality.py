"""Only a reliable second measurement can qualify a small three.js sample."""
from copy import deepcopy

import pytest

from greenware.matrix.sampling import qualification
from greenware.matrix.sheet import VIEWS, view_faults
from greenware.ops.matrix import EngineReport


def reports(mode):
    view = dict(outline=.01, outline_where={}, light_gain=None, parts={})
    views = {key: deepcopy(view) for key in VIEWS}
    large = deepcopy(views)
    small = views["right"]
    if mode == "outline":
        small.update(outline=1., sampling={k: dict(pixels=1, mean_cross_section_px=1) for k in ("sheet", "engine")})
    else:
        row = dict(hue_off=154., compared=True, sample_pixels=53, sheet=[94, 67, 67], engine=[36, 51, 63])
        small["parts"]["base"] = row
        large["right"]["parts"]["base"] = dict(row, hue_off=1., sample_pixels=5187)
    loaded = [dict(same_as_bundle=True, sha256="a"*64, file="item.glb", bytes=120)]
    first = EngineReport(engine="three", ok=False, checks={"pictures": {"views": views}},
                         mismatches=view_faults("right", "three", small), loaded=loaded)
    second = EngineReport(engine="three", ok=True, checks={"pictures": {"views": large}}, loaded=deepcopy(loaded))
    return first, second, {"right": {"common": 1366}}


@pytest.mark.parametrize("mode", ["outline", "hue"])
def test_qualify_only_the_same_reliably_remeasured_fault(mode):
    first, second, masks = reports(mode)
    assert qualification(first, second, masks, 1)
    assert not qualification(first, second, {}, 1)
    second.ok = False
    assert not qualification(first, second, masks, 1)
    second.ok = True
    second.loaded[0]["sha256"] = "b"*64
    assert not qualification(first, second, masks, 1)
    second.loaded = deepcopy(first.loaded)
    first.mismatches.append("missing material")
    assert not qualification(first, second, masks, 1)
    first.mismatches.pop()
    del second.checks["pictures"]["views"]["right"]
    assert not qualification(first, second, masks, 1)


def test_outline_requires_a_single_thin_part_and_real_coverage():
    first, second, masks = reports("outline")
    assert not qualification(first, second, masks, 2)
    assert not qualification(first, second, {"right": {"common": 0}}, 1)
    first.checks["pictures"]["views"]["right"]["sampling"]["engine"]["mean_cross_section_px"] = 4
    assert not qualification(first, second, masks, 1)


def test_unmeasured_or_unreliable_hue_cannot_rescue_a_bad_sample():
    first, second, masks = reports("hue")
    part = second.checks["pictures"]["views"]["right"]["parts"]["base"]
    for changes in [dict(hue_off=None), dict(hue_off=45), dict(compared=False), dict(sample_pixels=53),
                    dict(engine=[97, 97, 97], sheet=[110, 90, 90], hue_off=0.)]:
        old = part.copy()
        part.update(changes)
        assert not qualification(first, second, masks, 3)
        part.update(old)
    first.checks["pictures"]["views"]["right"]["parts"]["base"]["sample_pixels"] = 3000
    assert not qualification(first, second, masks, 3)


def test_cleanup_failure_cannot_turn_an_uncertain_recheck_into_success(monkeypatch, tmp_path):
    import importlib
    import tempfile
    from types import SimpleNamespace
    from greenware.matrix import sampling

    matrix = importlib.import_module("greenware.ops.matrix")
    first, second, panels = reports("outline")
    errors = list(first.mismatches)

    class Locked(tempfile.TemporaryDirectory):
        def __exit__(self, *args):
            super().__exit__(*args)
            raise PermissionError("locked")

    monkeypatch.setattr(tempfile, "TemporaryDirectory", Locked)
    monkeypatch.setattr(sampling, "explain", lambda *args, **kwargs: panels)
    monkeypatch.setattr(matrix, "_checked_report", lambda *args: (second, None))
    matrix._sampling_recheck(first, SimpleNamespace(sidecar={"parts": [{}]}), tmp_path, {})
    assert not first.ok and first.mismatches == errors
    assert first.checks["sampling_recheck"]["ok"] is None
