"""Brief output is opt-in, bounded and explicit about any omissions."""
import json
from pathlib import Path

import greenware as gw
from greenware.ops import cli


def test_brief_details_and_unknown_ids(capsys):
    ids = ["kind:box", "kind:loft", "api:material", "kind:not-a-real-kind"]
    full = gw.discover(ids=ids)
    brief = gw.discover(ids=ids, brief=True)
    assert brief.mode == "detail"
    assert brief.counts["entries"] == len(full.entries)
    assert brief.counts["unknown"] == 1
    assert "kind:not-a-real-kind" in brief.text()
    assert len(brief.model_dump_json()) < len(full.model_dump_json())
    assert cli.main(["discover", "--brief", "--ids", *ids, "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == brief.model_dump(mode="json")


def test_brief_caps_and_large_input():
    result = gw.discover(capabilities=True, brief=True)
    assert result.facts["greenware"] == gw.__version__
    assert result.facts["engines"] == gw.discover(capabilities=True).capabilities["engines"]
    result = gw.discover(ids=[f"unknown-{i}" for i in range(50)], brief=True)
    assert result.counts["unknown"] + result.counts["omitted_ids"] == 50
    assert len(result.model_dump_json().encode()) <= 4096
    assert result.omitted and "brief" in result.next


def test_brief_target_failure_survives_truncation():
    from greenware.ops.brief import measurements

    result = measurements({"asset": "lamp", "bundle_generation": "abc", "levels": [],
                           "targets": [{"name": "large", "passed": True, "values": ["x"] * 9000},
                                       {"name": "height", "passed": False}],
                           "targets_not_shown": 9, "targets_not_met_not_shown": 4,
                           "warnings": ["a" * 9000, "b" * 5000], "groups": [{}] * 99})
    assert result.counts["failed_targets"] == 5
    assert result.counts["targets"] == 11 and result.omitted["targets"] == 10
    assert result.omitted["warnings"] == 2 and "height" in result.text()
    assert len(result.model_dump_json().encode()) <= 4096


def test_brief_build_and_measure(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("box.gw.py").write_bytes((Path(__file__).parent / "programs/box.gw.py").read_bytes())
    built = gw.build(program="box.gw.py")
    full = gw.measure(bundle=built.bundle)
    brief = gw.measure(bundle=built.bundle, brief=True)
    assert brief.facts["bundle_generation"] == full.bundle_generation
    assert brief.facts["units"] == "m"
    assert brief.samples["levels"][0]["triangles"] == full.levels[0]["triangles"]
    assert "full" in brief.next
