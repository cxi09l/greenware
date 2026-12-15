"""Follow the round-one guidance through the author-facing routes."""

import asyncio
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

import greenware
from helpers.three_ways import cli, mcp, sdk, three_ways


ROOT = Path(__file__).parents[1]
AUTHOR_SKILL = ROOT / "src/greenware/guide/skills/greenware-author-asset/SKILL.md"


def test_mcp_delivery_and_gap_from_the_worked_example(workspace, monkeypatch):
    project = workspace / "handoff"
    greenware.init(path=str(project), skills=False)
    monkeypatch.chdir(project)
    skill = AUTHOR_SKILL.read_text(encoding="utf-8")
    (program,) = re.findall(r"```python\n(.*?)```", skill, flags=re.DOTALL)
    # Give the body group a second part, as in the stall author's failed gap query.
    program = program.replace(
        "    return a\n",
        '    a.part(box(0.08, 0.08, 0.08), group="body", material="oak", at=(1, 0, 0.04))\n'
        '    mount = a.part(box(0.2, 0.1, 0.05, turn=(0, 0, -90)),\n'
        '                   group="mount", material="oak", at=(2, 0, 0.04), turn=90)\n'
        '    a.attach("facing_out", on=mount)\n'
        "    return a\n",
    )

    result = mcp("build", program="delivery/lidded_box.gw.py", text=program, out="delivery")
    assert "error" not in result, result
    bundle = result["bundle"]
    assert bundle == "delivery/lidded_box"
    assert Path("delivery/lidded_box.gw.py").read_text(encoding="utf-8") == program
    assert (Path(bundle) / "sheet.png").is_file()
    mount = next(group for group in result["measures"]["groups"] if group["group"] == "mount")
    socket = next(frame for frame in result["measures"]["attachments"] if frame["name"] == "facing_out")
    assert mount["size"] == pytest.approx([0.2, 0.1, 0.05])
    assert socket["front"] == [1.0, 0.0, 0.0]

    refusal = three_ways("measure", bundle=bundle, gap=["body", "lid"])
    assert refusal["error"]["message"] == "'body' names several parts"
    assert mcp("measure", bundle=bundle, gap=[0, 1])["error"]["code"] == "BAD_ARGUMENT"

    # As printed in the skill, both list entries are strings over MCP even if they look like numbers.
    (example,) = re.findall(r'`(\{"bundle": "out/lidded_box", "gap": \["0", "1"\]\})`', skill)
    call = json.loads(example)
    answer = three_ways("measure", bundle=bundle, gap=call["gap"])
    assert answer["gap"]["parts"] == [0, 1]
    assert answer["gap"]["metres"] == pytest.approx(0.002, abs=1e-6)

    command = [sys.executable, "-m", "greenware", "measure", "--bundle", bundle, "--gap", "0", "1", "--json"]
    assert json.loads(subprocess.check_output(command, encoding="utf-8")) == answer

    # The author-facing skill and the live fallback must both keep the output folder on later calls.
    (guide,) = greenware.discover(ids=["guide:program-contract"]).entries
    instructions = guide["contract"]["delivery"].replace("'", '"')
    program_path = "delivery/lidded_box.gw.py"
    rebuild_call = 'build(program="delivery/<asset>.gw.py", out="delivery")'
    edit_call = (
        'edit(program="delivery/<asset>.gw.py", base=source_id, replacements=changes, out="delivery")'
    )
    for call in (rebuild_call, edit_call):
        assert call in skill and call in instructions

    rebuilt = mcp("build", program=program_path, out="delivery", params={"width": 0.7})
    assert rebuilt["bundle"] == bundle
    assert rebuilt["bundle_generation"] != result["bundle_generation"]
    measured = mcp("measure", bundle=bundle)
    lid = next(group for group in measured["groups"] if group["group"] == "lid")
    assert lid["size"][0] == pytest.approx(0.7)

    current = mcp("source", program=program_path)
    assert current["source"] == rebuilt["source"]
    old, new = '"width": 0.6', '"width": 0.8'
    updated = mcp("edit", program=program_path, base=current["source"],
                  replacements=[{"old": old, "new": new}], out="delivery")
    assert "error" not in updated, updated
    assert updated["bundle"] == bundle
    assert updated["bundle_generation"] != rebuilt["bundle_generation"]
    for path in (Path(program_path), Path(bundle) / "lidded_box.gw.py"):
        assert path.read_text(encoding="utf-8") == program.replace(old, new)
    assert not Path("out/lidded_box").exists()

    delivered = mcp("measure", bundle=bundle)
    assert delivered["bundle_generation"] == updated["bundle_generation"]
    lid = next(group for group in delivered["groups"] if group["group"] == "lid")
    assert lid["size"][0] == pytest.approx(0.8)
    checked = mcp("check", bundle=bundle)
    assert checked["ok"] and checked["integrity"] == "match"


def test_live_guidance_covers_the_calls_that_tripped_the_authors():
    ids = ["guide:program-contract", "guide:review-and-measures"]
    guide = greenware.discover(ids=ids)
    assert not guide.unknown and not guide.omitted_ids
    assert [entry["id"] for entry in guide.entries] == ids
    assert "out='delivery'" in guide.entries[0]["contract"]["delivery"]

    (source,) = greenware.discover(ids=["api:source"]).entries
    assert "skill Markdown" in source["contract"]["program"]
    assert all(name in source["contract"]["program"] for name in ids)

    (curves,) = greenware.discover(ids=["geom:curves"]).entries
    assert "samples=" in curves["contract"]["samples"]
    (picture,) = greenware.discover(ids=["api:picture"]).entries
    assert "authored rest pose" in picture["contract"]["views_pose"]
    assert "named group's" in picture["contract"]["views_framing"]

    misses = greenware.discover(ids=["api:group", "api:attachment"]).unknown
    assert {row["requested"]: row["suggestions"][0] for row in misses} == {
        "api:group": "api:part",
        "api:attachment": "api:attach",
    }
    assert greenware.discover(query="group a part").matches[0]["id"] == "api:part"
    assert greenware.discover(query="attachment point").matches[0]["id"] == "api:attach"
    assert not greenware.discover(query="author a hinge in an open pose").notes


def test_markdown_source_refusal_leads_to_live_guidance_over_stdio(workspace):
    markdown = Path("SKILL.md")
    markdown.write_text("skill file contents stay outside source", encoding="utf-8")
    program = markdown.as_posix()
    expected = sdk("source", program=program)
    assert cli("source", program=program) == expected
    assert expected["error"]["code"] == "NOT_A_PROGRAM"
    step = expected["error"]["next"]
    ids = ["guide:program-contract", "guide:review-and-measures"]
    assert f"discover(ids={ids!r})" in step
    assert "greenware discover --ids " + " ".join(ids) in step
    guide = cli("discover", ids=ids)
    assert [entry["id"] for entry in guide["entries"]] == ids

    async def ask():
        transport = StdioTransport(
            command=sys.executable,
            args=["-m", "greenware", "mcp", "--workspace", str(workspace)],
            env={"PYTHONPATH": str(ROOT / "src")},
        )
        async with Client(transport) as client:
            refusal = await client.call_tool("source", {"program": program}, raise_on_error=False)
            assert refusal.is_error
            assert json.loads(refusal.content[0].text) == expected
            discovered = await client.call_tool("discover", {"ids": ids})
            assert json.loads(discovered.content[0].text) == guide

    asyncio.run(ask())
