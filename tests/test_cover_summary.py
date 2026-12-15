"""A cover summary measures exactly the eight sides, reserving the elevated views for full reports."""
from pathlib import Path

import greenware
import pytest
import shapely


def test_summary_uses_only_the_eight_side_views_and_matches_the_full_report(workspace, monkeypatch):
    from greenware.measure import projection

    seen = []
    original = projection._view

    def record(projected, width, height, strip):
        seen.append(strip is not None)
        return original(projected, width, height, strip)

    Path("programs/screen.gw.py").write_text("""from greenware import Asset, box, drop
def build(p):
    a = Asset("screen")
    a.part(box(.55, .26, 1.), group="main", material="wood")
    a.part(box(.18, .22, .31), group="tip", material="wood", at=(.14,.03,.63))
    a.levels(2, tip=drop(1))
    a.targets(cover_by_band={1: .9}, warn="cover_by_band")
    return a
""")
    built = greenware.build("programs/screen.gw.py")
    monkeypatch.setattr(projection, "_view", record)
    summary = greenware.measure(bundle=built.bundle)
    assert seen == [True] * 16
    seen.clear()
    full = greenware.measure(bundle=built.bundle, detail="full")
    assert len(seen) == 32 and sum(seen) == 16
    for brief, exact in zip(summary.levels, full.levels, strict=True):
        assert brief["cover"] == {k: v for k, v in exact["cover"].items() if k != "fractions"}
        assert len(exact["silhouette"]["views"]) == 16
        assert "silhouette" not in brief
    assert summary.targets == full.targets


@pytest.mark.parametrize("fail_sides", [False, True])
def test_strip_cover_needs_all_sides_but_no_elevated_views(workspace, monkeypatch, fail_sides):
    from greenware.measure import projection

    Path("programs/panel.gw.py").write_text("""from greenware import Asset, box
def build(p):
    a = Asset("panel")
    a.part(box(.5,.4,.6), group="base", material="wood")
    a.targets(cover_by_band=.1, warn="cover_by_band")
    return a
""")
    bundle = greenware.build("programs/panel.gw.py").bundle
    expected = greenware.measure(bundle, detail="full").levels[0]["cover"]
    original = projection._view

    def selective(projected, width, height, strip):
        if (strip is not None) == fail_sides:
            raise shapely.errors.GEOSException("one set of angles could not be measured")
        return original(projected, width, height, strip)

    monkeypatch.setattr(projection, "_view", selective)
    brief = greenware.measure(bundle)
    full = greenware.measure(bundle, detail="full")
    assert brief.targets == full.targets
    assert full.targets[0]["passed"] == (not fail_sides)
    level = full.levels[0]
    assert level["silhouette"]["mean_area_m2"] is None
    assert len(level["silhouette"]["not_measured"]) == 8
    if fail_sides:
        assert "fractions" not in level["cover"] and level["cover"]["against_level_0"] is None
    else:
        assert level["cover"] == expected
        assert "no strip cover" not in level["silhouette"]["note"]
