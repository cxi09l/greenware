"""An assembly can check repeated contacts against one pinned generation."""
from pathlib import Path

import pytest

from greenware.ops.build import build
from helpers.three_ways import three_ways

PROGRAM = """from greenware import Asset, box

def build(p):
    frame = Asset("bench")
    frame.part(box(.8, .4, .04), group="base", material="oak", at=(0,0,.2))
    for i in (-1, 1):
        frame.part(box(.04,.04,.18), group="leg", material="iron", at=(.3*i,0,.09))
    frame.part(box(.1,.2,.04), group="plate", material="steel", at=(.2,0,.2))
    return frame
"""


@pytest.fixture
def bench(workspace):
    Path("bench.gw.py").write_text(PROGRAM, encoding="utf8")
    return build(program="bench.gw.py")


def test_automatic_gaps_distinguish_parent_joins_from_unchecked_supports(bench):
    from greenware.ops.measure import measure

    assert "no on= joins" in bench.text()
    program = """from greenware import Asset, box

def build(p):
    a = Asset("truck")
    rail = a.part(box(.4, 2, .1), group="frame", material="steel")
    a.part(box(.2, .3, .1), group="bracket", material="steel", on=rail, at=(0,0,.1))
    a.part(box(.8, 1, .1), group="tray", material="paint", at=(0,0,.26))
    return a
"""
    Path("truck.gw.py").write_text(program, encoding="utf8")
    truck = build(program="truck.gw.py")
    assert truck.measures.levels[0]["joins"]["count"] == 1
    assert truck.measures.levels[0]["joins"]["largest_m"] == pytest.approx(0., abs=1e-6)
    assert "on= joins only" in truck.text() and "1 pair" in truck.text()
    assert "on= joins only" in measure(truck.bundle).text()
    assert measure(truck.bundle, gap=["frame", "tray"]).gap["metres"] == pytest.approx(.16, abs=1e-6)


def test_contacts_in_order_with_duplicates_and_one_surface_read(bench, monkeypatch):
    from greenware.measure import report
    from greenware.ops.measure import measure

    seen = []
    original = report.read_surfaces
    def read(*args, **kw):
        seen.append(args[1])
        return original(*args, **kw)
    monkeypatch.setattr(report, "read_surfaces", read)
    result = measure(bench.bundle, gaps=["base:1", "0:2", "1:2", "2:1"])
    assert seen == [0]
    assert "1:2" in result.text() and "4 pairs" in result.text()
    assert result.bundle_generation == bench.bundle_generation
    assert result.rows() == 4
    assert [r["parts"] for r in result.gaps] == [[0, 1], [0, 2], [1, 2], [2, 1]]
    assert [r["metres"] for r in result.gaps] == pytest.approx([0., 0., .56, .56], abs=1e-6)
    assert "overlaps" in bench.text() and "flush_faces" in bench.text()


def test_batched_and_individual_distances_match_on_every_route(bench):
    got = three_ways("measure", bundle=bench.bundle, gaps=["1:2", "base:1", "plate:base"])
    for pair, row in zip((["1", "2"], ["base", "1"], ["plate", "base"]), got["gaps"], strict=True):
        single = three_ways("measure", bundle=bench.bundle, gap=pair)
        assert "gaps" not in single and single["gap"] == row
    for ask in ({"gaps": ["1:2", "base:leg"]}, {"gaps":["0"]}, {"gaps":["0:base"]},
                {"gap":["0","1"], "gaps":["1:2"]}, {"gaps":["1:2"], "level":5}):
        failed = three_ways("measure", bundle=bench.bundle, **ask)
        assert failed["error"]["code"] == "BAD_ARGUMENT", failed
        if ask["gaps"][-1] == "base:leg":
            assert "pair 2" in failed["error"]["message"]



def test_a_long_request_counts_omissions_and_full_returns_all(bench):
    from greenware.ops.measure import measure
    pairs = ["0:1", "2:1"] * 650
    summary = measure(bench.bundle, gaps=pairs)
    assert len(summary.model_dump_json()) <= 32_000
    assert len(summary.gaps) + summary.gaps_not_shown == len(pairs)
    assert summary.gaps_not_shown and "--detail full" in summary.text()
    whole = measure(bench.bundle, gaps=pairs, detail="full")
    assert whole.size == {"characters": len(whole.model_dump_json()), "rows": len(pairs)}
    assert "characters" in whole.text().splitlines()[0]
    assert "level 0" in whole.text().splitlines()[0]
    assert summary.gaps == whole.gaps[:len(summary.gaps)]
    assert [r["parts"] for r in whole.gaps] == [[0, 1], [2, 1]] * 650


def test_paths_are_refused_and_pasted_lists_retain_the_pairs(bench):
    from greenware.errors import GreenwareError
    from greenware.ops.measure import measure
    with pytest.raises(GreenwareError) as error:
        measure(bench.bundle, gaps=[Path("base:2")])
    assert error.value.code == "BAD_ARGUMENT" and "pair 1" in error.value.message
    with pytest.raises(GreenwareError) as pasted:
        measure(bench.bundle, gaps="base:2,1:3")
    assert "['base:2', '1:3']" in pasted.value.next
