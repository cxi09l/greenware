"""M1-59: the grammar card holds every public name, fits its budget, and is what an author is given first."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from greenware import geom
from greenware.guide.card import CARD_CHARS, card_text
from greenware.guide.catalog import ASSET_METHODS
from greenware.ops.table import load_all
from helpers import three_ways as tw


def test_the_card_fits_its_budget():
    assert len(card_text()) <= CARD_CHARS


def test_every_public_name_is_on_the_card():
    import inspect

    import greenware

    card = card_text()
    for name in ASSET_METHODS:
        assert f"`asset.{name}(" in card, name
    for name in geom.__all__:
        assert f"`geom.{name}(" in card, name
    for name in load_all():
        assert f"- `{name}(" in card, name
    for name in greenware.__all__:
        value = getattr(greenware, name)
        if inspect.isfunction(value) or name in ("Asset", "GreenwareError"):
            assert f"`{name}(" in card, name


def test_every_argument_is_on_its_own_line_of_the_card():
    import re

    from greenware.guide.catalog import _live_callables, live_arguments

    lines = card_text().splitlines()
    for eid, live in live_arguments().items():
        shown = " ".join(re.search(r"\((.*?)\)`: ", line).group(1) for line in lines
                         if any(line.startswith(f"- `{name}(") for name, _ in _live_callables()[eid]))
        for argument in live["arguments"]:
            assert re.search(rf"\b{re.escape(argument)}\b", shown), f"{eid}: {argument}: {shown}"


@pytest.mark.parametrize("wanted, nearest", [("kind:boxx", "kind:box"), ("kind:cylindr", "kind:cylinder"),
                                             ("api:attatch", "api:attach"), ("atach", "api:attach")])
def test_an_unknown_id_answers_with_the_nearest_names(wanted, nearest):
    (row,) = tw.sdk("discover", ids=[wanted])["unknown"]
    assert row["suggestions"][0] == nearest, row


def test_discover_with_no_arguments_returns_it():
    assert tw.every_route("discover")["card"] == card_text()
    assert tw.sdk("discover", query="hinge").get("card") is None


def test_the_command_line_prints_it(capsys):
    from greenware.ops import cli

    assert cli.main(["discover"]) == 0
    assert card_text().splitlines()[0] in capsys.readouterr().out


@pytest.mark.parametrize("harness, place", [("codex", ".agents/skills"), ("claude-code", ".claude/skills")])
def test_init_writes_it_beside_the_skills(tmp_path, harness, place):
    assert "error" not in tw.sdk("init", path=str(tmp_path / "ws"), harness=harness)
    assert (tmp_path / "ws" / place / "GRAMMAR.md").read_text(encoding="utf-8") == card_text()
    assert "GRAMMAR.md" in (tmp_path / "ws" / "AGENTS.md").read_text(encoding="utf-8")


def test_the_server_serves_it():
    from fastmcp import Client

    from greenware.ops.mcp import server

    async def read():
        async with Client(server()) as client:
            return (await client.read_resource("greenware://guide/card"))[0].text

    assert asyncio.run(read()) == card_text()


def test_the_author_skill_reads_it_first():
    skill = Path(__file__).resolve().parents[1] / "src/greenware/guide/skills/greenware-author-asset/SKILL.md"
    text = skill.read_text(encoding="utf-8")
    assert "GRAMMAR.md" in text and text.index("GRAMMAR.md") < text.index("```")
