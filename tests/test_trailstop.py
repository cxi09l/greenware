"""A small visible gap can survive all the way to the simplest detail level."""
from pathlib import Path

import pytest

from greenware.bundle.write import write_bundle
from greenware.ops.build import build_bundle
from greenware.ops.measure import measure


BENCH = Path(__file__).resolve().parents[1] / "examples/trailstop/bench.gw.py"


@pytest.mark.parametrize("width", [.95, 1.4, 1.8, 2.1])
def test_back_boards_touch_both_uprights_at_every_width_and_level(workspace, width):
    source = Path("programs/bench.gw.py")
    source.write_bytes(BENCH.read_bytes())
    record, levels, data = build_bundle(source.as_posix(), params={"width": width})
    out = Path("out/bench")
    write_bundle(data, out)
    assert [level.triangles for level in levels] == [972, 204, 192]
    boards = [i for i, part in enumerate(record.parts) if part.group == "back"]
    uprights = [i for i, part in enumerate(record.parts) if part.group == "upright"]
    assert (len(boards), len(uprights)) == (3, 2)
    pairs = [f"{board}:{post}" for board in boards for post in uprights]
    for level in range(3):
        rows = measure(out.as_posix(), gaps=pairs, level=level).gaps
        assert [row["metres"] for row in rows] == pytest.approx([0.] * 6, abs=1e-5)
        graph = measure(out.as_posix(), contacts=True, level=level).contacts
        assert graph["component_count"] == 1


def test_saved_bench_in_the_collection_guide_keeps_a_comparable_width(workspace):
    import greenware
    from helpers.three_ways import sdk

    Path("programs/bench.gw.py").write_bytes(BENCH.read_bytes())
    built = greenware.build("programs/bench.gw.py")
    saved = greenware.save(bundle=built.bundle, generation=built.bundle_generation)
    child = sdk("remix", revision=saved.revision, name="overlook", trust=True)
    sweep = greenware.build(child["program"], extremes=3)
    assert sweep.ok and [r.build for r in sweep.builds] == ["default", "width-lowest", "width-highest"]
    for row, width in zip(sweep.builds, (1.4, .95, 2.1), strict=True):
        bounds = measure(row.bundle).levels[0]["bounds_m"]
        assert bounds["max"][0] - bounds["min"][0] == pytest.approx(width)
        assert measure(row.bundle, contacts=True).contacts["component_count"] == 1
