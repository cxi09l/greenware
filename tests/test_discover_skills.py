"""M1-06: live discovery catalog, SDK/CLI/MCP parity, budget guards, and executable starter snippet."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from greenware import geom
from greenware.guide.catalog import all_entries
from greenware.ops.discover import discover
from greenware.record.schema import KINDS
from helpers.three_ways import cli, mcp, sdk, three_ways


def test_discover_catalog_tracks_live_kinds_and_geom_helpers():
    caps = three_ways("discover", capabilities=True)["capabilities"]
    assert set(caps["part_kinds"]) == set(KINDS)
    assert set(caps["geom_helpers"]) == set(geom.__all__)
    assert "discover" in caps["operations"]
    assert "numpy" in caps["packages_available"] and caps["packages_available"]["numpy"] is True

    kind_names = {e["name"] for e in all_entries() if e["kind"] == "kind"}
    assert set(KINDS) <= kind_names
    geom_text = " ".join(e["summary"] + " " + " ".join(e["aliases"]) for e in all_entries() if e["kind"] == "geom")
    for helper in geom.__all__:
        assert helper in geom_text, f"geom helper {helper} missing from discovery catalog"


def test_discover_modes_three_ways_and_cli_detail_rendering(workspace):
    ov = three_ways("discover")
    assert ov["mode"] == "overview"
    assert ov["overview"]["frame"] == {"units": "m", "up": "+z", "front": "-y", "angles": "degrees"}
    assert "cavities-and-clearances" in ov["overview"]["techniques"]
    assert len(ov["overview"]["skills"]) == 3

    # Search returns relevant ranked hits and returns honest empty list on gibberish.
    hits = three_ways("discover", query="hinge")
    assert hits["mode"] == "search" and hits["matches"]
    assert hits["matches"][0]["id"] in ("api:moves", "technique:kinematic-joints")
    empty = three_ways("discover", query="zxqvbnm_nonexistent_widget")
    assert empty["mode"] == "search" and empty["matches"] == []

    # Detail lookup includes exact contract + limitations and CLI text renders them too.
    det = three_ways("discover", ids=["kind:cut", "api:material", "api:edit"])
    assert det["mode"] == "detail" and len(det["entries"]) == 3
    by_id = {e["id"]: e for e in det["entries"]}
    assert "replacements_schema" in by_id["api:edit"]["contract"]
    text = discover(ids=["kind:cut", "api:material"]).text()
    assert "contract:" in text and "limitations:" in text and "coplanar_tip:" in text


def test_discover_rejects_conflicting_modes_and_caps_unknown_id_echo(workspace):
    bad = three_ways("discover", query="box", capabilities=True)
    assert bad["error"]["code"] == "BAD_ARGUMENT"

    # Malicious oversized unknown IDs must be truncated so MCP responses stay well under 20,000 chars.
    huge = "x" * 25_000
    res = three_ways("discover", ids=[huge, "not_a_real_id"])
    assert res["mode"] == "detail" and len(res["unknown"]) == 2
    assert len(res["unknown"][0]["requested"]) <= 80
    assert len(json.dumps(res)) < 20_000


def test_discover_starter_snippet_builds_cleanly(workspace):
    starter = sdk("discover")["overview"]["starter"]
    prog = workspace / "programs" / "sample_prop.gw.py"
    prog.write_text(starter, encoding="utf-8")
    built = sdk("build", program="programs/sample_prop.gw.py")
    assert "error" not in built, built
    assert built["warnings"] == []
    assert sdk("check", bundle=built["bundle"])["ok"]


def test_discover_documents_studs_grid_rojo_and_skills_location(workspace, monkeypatch):
    studs_hits = three_ways("discover", query="studs")
    assert studs_hits["matches"] and studs_hits["matches"][0]["id"] == "api:measure"
    rojo_hits = three_ways("discover", query="rojo")
    assert rojo_hits["matches"] and rojo_hits["matches"][0]["id"] == "api:roblox"

    # Unrelated queries keep their ranking without alias bleed.
    assert three_ways("discover", query="sheet grid")["matches"][0]["id"] == "api:sheet"
    play_anim = [m["id"] for m in three_ways("discover", query="play animation")["matches"][:2]]
    assert "api:roblox" not in play_anim

    det = three_ways("discover", ids=["api:measure", "api:roblox"])
    by_id = {e["id"]: e for e in det["entries"]}
    assert "0.28 m/stud" in by_id["api:measure"]["contract"]["studs"]
    assert "(x, z, -y)" in by_id["api:measure"]["contract"]["studs"]
    assert "footprint" in by_id["api:measure"]["contract"]["grid"]
    assert "195,000" in by_id["api:roblox"]["limits"]

    overview_text = discover().text()
    assert ".agents/skills/" in overview_text and "when initialized with greenware init --skills" in overview_text
    # Outside a workspace, capabilities explains how skills are installed; inside an initialized workspace, it does not.
    caps_outside = discover(capabilities=True).text()
    assert "when initialized with greenware init --skills" in caps_outside
    inited = sdk("init", path=str(workspace / "ws"), skills=True)
    assert "error" not in inited, inited
    monkeypatch.chdir(workspace / "ws")
    caps_in_ws = discover(capabilities=True).text()
    assert "(in .agents/skills/)" in caps_in_ws and "greenware init --skills" not in caps_in_ws
