"""Every MCP tool meets the limits harnesses impose (Kiln's registry contract, as a lesson)."""
from __future__ import annotations

import asyncio
import inspect
import json
from pathlib import Path

import pytest

from greenware.ops.cli import app
from greenware.ops.table import load_all


def _tools():
    from fastmcp import Client

    from greenware.ops.mcp import server

    async def go():
        async with Client(server(everything=True)) as c:
            return await c.list_tools()

    return asyncio.run(go())


def test_tool_schemas_within_harness_limits():
    tools = _tools()
    assert tools, "no tools registered"
    total = 0
    for t in tools:
        schema = t.input_schema
        raw = json.dumps(schema, separators=(",", ":"))
        total += len(raw) + len(t.description or "")
        assert schema.get("type") == "object", t.name
        assert not {"oneOf", "anyOf", "allOf"} & set(schema), f"{t.name}: no combinator at the root"
        assert len(raw) <= 5000, f"{t.name}: schema is {len(raw)} bytes"
        assert t.description and len(t.description) <= 1024, f"{t.name}: description length"
        assert t.output_schema is None, f"{t.name}: no output schema, so no structured content"
    assert total <= 45000


def test_same_operations_and_arguments_every_way():
    ops = load_all()
    mcp_tools = {t.name: set(t.input_schema.get("properties", {})) for t in _tools()}
    cli_commands = set(app())  # an App iterates over its command names
    for name, op in ops.items():
        params = set(inspect.signature(op.fn).parameters)
        assert mcp_tools[name] == params, name
    assert set(ops) <= cli_commands, f"CLI lacks {set(ops) - cli_commands}"


# Each response has its own size limit. The full measure reports its size and has no cap.
REPORT_BUDGET = 32_000
MCP_BUDGET = 20_000  # every default answer without a limit of its own


def _within_its_limit(op: str, text: str) -> None:
    """One operation's MCP text held to that answer's own limit."""
    from greenware.measure.report import REPORT_CHARS
    from greenware.record.limits import LIMITS

    if op in ("build", "edit", "measure"):
        assert len(text) <= REPORT_CHARS, f"{op}: a {len(text):,}-character report"
    elif op == "source":
        shown = sum(len(e["text"]) for e in json.loads(text)["excerpts"])
        assert shown <= LIMITS["source_chars"], f"source: {shown:,} characters of program"
        assert len(text) - shown <= MCP_BUDGET, f"source: {len(text) - shown:,} characters besides the program"
    else:
        assert len(text) <= MCP_BUDGET, f"{op}: {len(text):,} characters"
REFERENCE = sorted(p.name for p in (Path(__file__).parent / "programs").glob("*.gw.py"))


def _answers(program: str) -> dict[str, str]:
    """Each operation's MCP text for one program, as a harness receives it."""
    from fastmcp import Client

    from greenware.ops.mcp import server

    async def go():
        out = {}
        async with Client(server()) as c:
            async def call(op, **kw):
                res = await c.call_tool(op, kw, raise_on_error=False)
                (text,) = [x.text for x in res.content if getattr(x, "type", None) == "text"]
                assert not res.is_error, (op, text[:2000])
                out[op] = text
                return json.loads(text)

            built = await call("build", program=f"programs/{program}")
            await call("measure", bundle=built["bundle"])
            await call("check", bundle=built["bundle"], program=f"programs/{program}")
            await call("source", program=f"programs/{program}")
            await call("sheet", bundle=built["bundle"])
            first = (Path("programs") / program).read_text(encoding="utf-8").splitlines()[0]
            await call("edit", program=f"programs/{program}", base=built["source"],
                       replacements=[{"old": first, "new": first + " "}])
        return out

    return asyncio.run(go())


@pytest.mark.parametrize("program", REFERENCE)
def test_every_answer_fits_its_own_limit(workspace, program):
    (workspace / ".greenware").mkdir()
    (workspace / ".greenware" / "workspace.json").write_text('{"greenware": "workspace-1", "name": "t"}\n',
                                                             encoding="utf-8")
    answers = _answers(program)
    for op, text in answers.items():
        _within_its_limit(op, text)
    for op in ("build", "edit"):
        assert len(answers[op]) <= REPORT_BUDGET, f"{op} on {program}: a {len(answers[op]):,}-character report"
        parsed = json.loads(answers[op])
        assert all(lv["draw_calls"] >= 1 for lv in parsed["levels"])


LARGE = """\
import numpy as np

from greenware import Asset, mesh


def build(p):
    a = Asset("large")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    for i in range(160):
        strip = [(-1, -0.2, 0), (1, -0.2, 0), (1, 0.2, 0), (-1, 0.2, 0)]
        wall = [(0.013, -0.5, -0.5), (0.013, 0.5, -0.5), (0.013, 0.5, 0.5), (0.013, -0.5, 0.5)]
        group = (f"g{i:02d}_" + "roof_panel_with_a_long_descriptive_name_" * 2)[:60]
        part = a.part(mesh(np.array(strip + wall) * 1.37, [[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]],
                           two_sided=True), group=group, material="grey",
                      at=(3.1 * i + 0.123, 1.7 * i - 0.456, 0.789), turn=(7.3 * i, 11.1 * i, 23.7 * i))
        a.attach((f"p{i:02d}_" + "handle_mount_point_with_a_long_descriptive_name_" * 2)[:50], on=part,
                 at=(0.0123, -0.0456, 0.0789))
    return a
"""


def test_every_default_answer_on_a_large_asset_fits_the_budgets(workspace):
    """Forty mesh() parts, each its own group with a 60-character name, each open, each crossing itself, each
    with an attachment point of a 50-character name: every list the summary holds is long. Every default answer,
    the default measure among them, fits its own limit: the build, edit and measure reports 32,000 characters. So do
    the grammar card and twenty entries in full."""
    (workspace / ".greenware").mkdir()
    (workspace / ".greenware" / "workspace.json").write_text('{"greenware": "workspace-1", "name": "t"}\n',
                                                             encoding="utf-8")
    (workspace / "programs" / "large.gw.py").write_text(LARGE, encoding="utf-8")
    answers = _answers("large.gw.py")
    assert set(answers) == {"build", "measure", "check", "source", "sheet", "edit"}
    for op, text in answers.items():
        _within_its_limit(op, text)
    for op in ("build", "edit", "measure"):
        assert len(answers[op]) <= REPORT_BUDGET, f"{op}: a {len(answers[op]):,}-character answer"
    measures = json.loads(answers["measure"])
    assert measures["self_crossing_not_shown"] > 0 and measures["groups_not_shown"] > 0
    assert measures["levels"][0]["closure"]["open_not_shown"]["groups"] > 0
    # discover's first answer: the card within its limit, and the rest of the answer small; twenty entries in full.
    from greenware.guide import catalog
    from greenware.guide.card import CARD_CHARS

    first = _mcp_text("discover")
    card = json.loads(first)["card"]
    assert len(card) <= CARD_CHARS and len(first) - len(card) <= MCP_BUDGET, (len(card), len(first))
    largest = [e["id"] for e in sorted(catalog.all_entries(), key=lambda e: -len(str(e)))][:catalog.MAX_DETAIL_IDS]
    assert len(_mcp_text("discover", ids=largest)) <= catalog.MAX_DETAIL_CHARS


def _mcp_text(op: str, **kw) -> str:
    from fastmcp import Client

    from greenware.ops.mcp import server

    async def go():
        async with Client(server()) as c:
            res = await c.call_tool(op, kw, raise_on_error=False)
        (text,) = [x.text for x in res.content if getattr(x, "type", None) == "text"]
        assert not res.is_error, (op, text[:2000])
        return text

    return asyncio.run(go())


OPEN_PART = """\
from greenware import Asset, box, ribbon


def build(p):
    a = Asset("tab")
    base = a.part(box(0.2, 0.2, 0.02), group="base", material="wood")
    for i in range(12):
        a.part(ribbon(0.1, 0.02), group="flag", material="cloth", on=base, at=(0.015 * i - 0.08, 0, 0.01))
    return a
"""


def test_the_default_report_names_open_parts_and_the_full_measure_keeps_every_array(workspace):
    from helpers.three_ways import three_ways

    (workspace / "programs" / "tab.gw.py").write_text(OPEN_PART, encoding="utf-8")
    built = three_ways("build", program="programs/tab.gw.py")
    (level,) = built["measures"]["levels"]
    first = sorted(range(1, 13))[:8]
    assert level["closure"] == {"parts": 13, "closed": 1, "open": {"flag": {"count": 12, "parts": first}}}
    assert level["draw_calls"] == 2
    assert "silhouette" not in level and "cover" not in level  # no cover target: no strip cover
    assert three_ways("measure", bundle=built["bundle"]) == built["measures"]
    full = three_ways("measure", bundle=built["bundle"], detail="full")
    (whole,) = full["levels"]
    assert sorted(whole["closure"], key=int) == [str(i) for i in range(13)]
    assert whole["closure"]["0"]["closed"] and not whole["closure"]["12"]["closed"]
    assert whole["cover"]["strip_width_m"] == 1.2 and whole["silhouette"]["views"]
