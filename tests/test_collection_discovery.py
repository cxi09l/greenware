"""An installed agent can find reviewed work without gaining new automatic actions."""
from greenware.guide import skill_names
from greenware.ops.discover import discover
from greenware.ops.source import AROUND_MAX
from greenware.ops.table import load_all
from greenware.record.limits import LIMITS
from helpers.three_ways import three_ways


def test_show_all_installed_commands_and_distinguish_manual_remix():
    caps = three_ways("discover", capabilities=True)["capabilities"]
    assert caps["operations"] == sorted(load_all(collection=True))
    assert {s["name"] for s in caps["skills"]} == set(skill_names())
    assert "remix" in caps["collection"]["sdk_cli_only"]
    assert "remix" not in caps["collection"]["mcp_tools"]
    assert {"first_look", "save", "fetch", "export"} <= set(caps["collection"]["mcp_tools"])
    text = discover(capabilities=True).text()
    assert "greenware mcp --collection" in text and "greenware-remix-asset" in text


def test_excerpts_distinguish_the_radius_from_the_total_budget():
    text = discover(ids=["api:source"]).text()
    assert f"around from 0 to {AROUND_MAX} lines on each side" in text
    assert f"together can return up to {LIMITS['source_lines']} lines" in text
