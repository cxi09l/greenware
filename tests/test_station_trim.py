"""The teaching edit must keep both assembled window joints clean on every level."""
import pytest

import greenware as gw
from greenware import examples


@pytest.mark.parametrize("params", [{}, {"sill_radius": .012}])
def test_station_window_trim_meets_without_overlapping(workspace, params):
    entry = examples.copy("example:solid_edges/station", out="programs")
    built = gw.build(program=entry.relative_to(workspace).as_posix(), params=params)
    levels = gw.measure(bundle=built.bundle, detail="full").levels
    assert len(levels) == 3
    for level in levels:
        assert "flush_faces" not in level, level.get("flush_faces")
        # Removing the sides also clears the report. Check all eight pieces and
        # the lower and upper joints of each upright in the delivered geometry.
        parts = gw.read(built.bundle, level=level["level"]).parts
        spans = sorted((p.positions[:, 2].min(), p.positions[:, 2].max()) for p in parts if p.group == "casing")
        expected = [(.99, 1.05)] * 2 + [(1.05, 2.10)] * 4 + [(2.10, 2.17)] * 2
        for span, ends in zip(spans, expected, strict=True):
            assert span == pytest.approx(ends, abs=1e-6)
