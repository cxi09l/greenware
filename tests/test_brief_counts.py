import json

from greenware.ops import cli
from greenware.ops.brief import measurements


def test_ascii_cli_budget_covers_unicode_ids(capsys):
    names = ["灯" * 90 + str(i) for i in range(12)]
    assert cli.main(["discover", "--ids", *names, "--brief", "--json"]) == 0
    result = capsys.readouterr().out
    assert len(result.encode("utf8")) <= 4096
    assert json.loads(result)["counts"]["unknown"] == 12


def test_skipped_crossings_are_not_reported_as_faults():
    result = measurements({"self_crossing": [{"checked": False}, {"checked": True, "pairs": 2}],
                           "self_crossing_not_shown": 2, "not_checked_not_shown": 4})
    assert result.counts["self_crossing"] == 3 and result.omitted["self_crossing"] == 2
    assert result.counts["not_checked"] == 5 and result.omitted["not_checked"] == 4
    assert result.samples["self_crossing"][0]["pairs"] == 2
