"""MS-15: larger reading limits.

- The grammar card may be up to 40,000 characters, and each entry on it carries its limits and a one-line example,
  read from the same catalogue entry `discover(ids=[...])` gives in full.
- The build report may be up to 32,000 characters: the summary comes first, and nothing is left out below that size.
- `source` gives a whole program up to 64,000 characters; its find and line arguments stay for longer ones.
- `discover` returns up to 12 entries by default and 20 ids in full.

Each answer is the same through the SDK, the command line and MCP."""
from __future__ import annotations

import asyncio
import json

import pytest

import greenware
from greenware.guide import catalog
from greenware.guide.card import CARD_CHARS, _one_line, card_text
from greenware.record.limits import LIMITS
from helpers.three_ways import every_route

REPORT_CHARS = 32_000
OLD_REPORT_CHARS = 8_192


def mcp_text(op: str, **kw) -> str:
    """One operation's MCP text as a harness receives it: the characters a size counts."""
    from fastmcp import Client

    from greenware.ops.mcp import server

    async def go():
        async with Client(server()) as client:
            res = await client.call_tool(op, kw, raise_on_error=False)
        (text,) = [c.text for c in res.content if getattr(c, "type", None) == "text"]
        assert not res.is_error, text[:2000]
        return text

    return asyncio.run(go())


# --- the grammar card ---------------------------------------------------------------------------------------------


def test_the_card_is_held_to_40000_characters():
    assert CARD_CHARS == 40_000
    assert len(card_text()) <= 40_000


def test_every_entry_on_the_card_carries_its_limits_and_an_example():
    """Each entry that describes something an author calls is on the card with its example on one line, and its
    limits where it has any, both as `discover(ids=[...])` gives them."""
    card = card_text().splitlines()
    entries = catalog.entries_by_id()
    with_limits = 0
    for eid in catalog._live_callables():
        entry = entries[eid]
        assert entry["example"], f"{eid} has no example for the card"
        assert f"  example: `{entry.get('example_line') or _one_line(entry['example'])}`" in card, eid
        if entry["limits"]:
            with_limits += 1
            assert f"  limits: {entry['limits']}" in card, eid
    assert with_limits >= 45, with_limits
    # Each example on the card is one line of Python an author can copy.
    import ast

    for line in card:
        if line.startswith("  example: `"):
            ast.parse(line[len("  example: `"):-1])
    # An example's line follows its entry's signatures, and no line under a signature starts like a signature.
    assert not any(line.startswith("  - `") for line in card)


def test_an_entry_s_limits_are_the_code_s_own():
    """The numbers on the card are read from the limits table, so they change with it."""
    entries = catalog.entries_by_id()
    assert f"{LIMITS['outline_points']:,}" in entries["kind:loft"]["limits"]
    assert f"{LIMITS['round_sides']:,}" in entries["kind:revolve"]["limits"]
    assert f"{LIMITS['boolean_shapes']}" in entries["kind:cut"]["limits"]
    assert f"{LIMITS['mesh_vertices']:,}" in entries["kind:mesh"]["limits"]
    assert f"{LIMITS['source_chars']:,}" in entries["api:source"]["limits"]
    assert f"{LIMITS['scene_placements']:,}" in entries["api:scene"]["limits"]
    assert f"{catalog.MAX_DETAIL_IDS}" in entries["api:discover"]["limits"]
    assert f"{REPORT_CHARS:,}" in entries["api:build"]["limits"]
    # Stated once: the limits are no longer repeated in a contract.
    for eid in ("kind:cut", "kind:join", "kind:intersect", "api:picture", "guide:program-contract"):
        assert "limits" not in entries[eid]["contract"], eid


def test_discover_gives_an_entry_s_limits_on_three_routes(workspace):
    answer = every_route("discover", ids=["kind:sweep"])
    (entry,) = answer["entries"]
    assert entry["limits"] == catalog.entries_by_id()["kind:sweep"]["limits"] and entry["limits"]
    assert f"  limits:    {entry['limits']}" in greenware.discover(ids=["kind:sweep"]).text()


# --- discover -----------------------------------------------------------------------------------------------------

WORDS = ["hinge", "part", "lid", "rounded box", "texture", "bevel the edges", "attachment point", "far levels", ""]


@pytest.mark.parametrize("words", WORDS)
def test_a_search_gives_twelve_matches_and_the_first_five_are_as_they_were(words):
    """The default is 12. The first five of them are the five a search of five gives, in the same order."""
    every = greenware.discover(query=words).matches
    assert len(every) <= 12
    assert [m["id"] for m in every[:5]] == [m["id"] for m in greenware.discover(query=words, limit=5).matches]
    assert every == greenware.discover(query=words, limit=12).matches


def test_twelve_matches_on_three_routes(workspace):
    answer = every_route("discover", query="part")
    assert len(answer["matches"]) == 12, [m["id"] for m in answer["matches"]]


def test_twenty_ids_come_whole_on_three_routes(workspace):
    """The twenty largest entries come in full, none cut; a twenty-first is named in omitted_ids."""
    largest = [e["id"] for e in sorted(catalog.all_entries(), key=lambda e: -len(str(e)))]
    assert catalog.MAX_DETAIL_IDS == 20
    answer = every_route("discover", ids=largest[:20])
    assert [e["id"] for e in answer["entries"]] == largest[:20] and answer["omitted_ids"] == []
    assert sum(len(str(e)) for e in catalog.all_entries() if e["id"] in largest[:20]) <= catalog.MAX_DETAIL_CHARS
    more = every_route("discover", ids=largest[:21])
    assert len(more["entries"]) == 20 and more["omitted_ids"] == [largest[20]]


# --- source -------------------------------------------------------------------------------------------------------


def _program(name: str, chars: int) -> str:
    """A program of about `chars` characters: the box program and comment lines."""
    from pathlib import Path

    body = Path("programs/box.gw.py").read_text(encoding="utf-8").replace('Asset("box")', f'Asset("{name}")')
    lines, i = [], 0
    while len(body) + sum(map(len, lines)) < chars - 40:
        lines.append(f"# note {i}: " + "w" * (i % 60) + "\n")
        i += 1
    return body + "".join(lines)


def test_source_gives_a_whole_program_up_to_64000_characters_on_three_routes(workspace):
    """With no find and no line, the whole program; find and line still read part of it."""
    from pathlib import Path

    assert LIMITS["source_chars"] == 64_000
    text = _program("whole", 63_900)
    Path("programs/whole.gw.py").write_text(text, encoding="utf-8")
    assert 63_000 < len(text) <= 64_000
    answer = every_route("source", program="programs/whole.gw.py")
    (excerpt,) = answer["excerpts"]
    assert not answer["truncated"] and excerpt["start"] == 1 and excerpt["end"] == answer["lines"]
    assert excerpt["text"] + "\n" == text
    part = every_route("source", program="programs/whole.gw.py", find="# note 40:", around=2)
    assert part["matches"] == 1 and len(part["excerpts"]) == 1
    # One character past it: the first lines, and the line to read on from.
    Path("programs/whole.gw.py").write_text(text + "# " + "w" * 200 + "\n", encoding="utf-8")
    longer = greenware.source(program="programs/whole.gw.py")
    assert longer.truncated and sum(len(e.text) for e in longer.excerpts) <= 64_000
    assert f"read on from line {longer.excerpts[-1].end + 1}" in longer.text()


# --- the build report ---------------------------------------------------------------------------------------------

# Forty groups and forty attachment points with 50-character names, moved and turned by uneven amounts, as in
# tests/test_measure_frames.py: at 8,192 characters the summary left most of them out.
FORTY = '''from greenware import Asset, box


def build(p):
    a = Asset("forty")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    for i in range(40):
        group = ("cabinet_door_panel_with_a_long_descriptive_name_" + "x" * 50)[:48] + f"{i:02d}"
        point = ("handle_mount_point_with_a_long_descriptive_name_" + "x" * 50)[:48] + f"{i:02d}"
        part = a.part(box(0.1 + 0.0137 * i, 0.1234, 0.0567), group=group, material="grey",
                      at=(0.2371 * i, 0.0413 * i - 0.731, 0.05 + 0.0173 * i), turn=(7.3 * i, 11.7 * i, 13.1 * i))
        a.attach(point, on=part, at=(0.0123, -0.0456, 0.0789))
    return a
'''


def test_a_report_that_left_rows_out_at_8192_now_shows_them_all(workspace):
    """The build report holds all forty groups and attachment points, with no count of rows left out, the same on
    the SDK, the command line and MCP. It is longer than 8,192 characters, so the old limit cut it."""
    from greenware.measure import report

    assert report.REPORT_CHARS == REPORT_CHARS
    (workspace / "programs" / "forty.gw.py").write_text(FORTY, encoding="utf-8")
    text = mcp_text("build", program="programs/forty.gw.py")
    assert OLD_REPORT_CHARS < len(text) <= REPORT_CHARS, len(text)
    built = every_route("build", program="programs/forty.gw.py")
    res = built["measures"]
    assert len(res["attachments"]) == 40 and len(res["groups"]) == 40
    assert not [k for k in res if k.endswith("_not_shown")], res.keys()
    assert not [k for k in built if k.endswith("_not_shown") and built[k]], built.keys()
    assert "size" not in built
    measured = every_route("measure", bundle=built["bundle"])
    assert measured == res
    full = greenware.measure(bundle=built["bundle"], detail="full").model_dump(mode="json")
    assert res["groups"] == full["groups"]
    assert [{k: v for k, v in a.items() if k not in report.SUMMARY_LEAVES_OUT} for a in full["attachments"]] == \
        res["attachments"]
    assert "more groups" not in greenware.measure(bundle=built["bundle"]).text()


FORTY_MATERIALS = '''from greenware import Asset, box


def build(p):
    a = Asset("paints")
    for k in range(40):
        name = (f"m{k:03d}_" + "a_long_descriptive_name_to_fill_the_report_" * 3)[:64]
        a.material(name, base_color=(0.4, 0.5, 0.3))
        a.part(box(0.1, 0.1, 0.1), group=f"g{k:02d}", material=name, at=(0.3 * k, 0, 0.05))
    return a
'''


def test_forty_long_material_names_come_whole(workspace):
    """At 8,192 characters the materials' share left some of these out; at 32,000 every one is shown, as the summary
    that fits is."""
    (workspace / "programs" / "paints.gw.py").write_text(FORTY_MATERIALS, encoding="utf-8")
    built = every_route("build", program="programs/paints.gw.py")
    assert len(built["materials"]) == 40 and not built.get("materials_not_shown"), built.get("materials_not_shown")
    assert len(mcp_text("build", program="programs/paints.gw.py")) <= REPORT_CHARS


# --- MS-15 review: the edges -------------------------------------------------------------------------------------

def _cut_whole_read_is_exact(answer: dict, text: str) -> None:
    """A whole read of a program too long for one answer: lines 1 to k unbroken, k the most whole lines that fit in
    the characters' limit, and the answer says where to read on."""
    rows = text.split("\n")
    if rows[-1] == "":
        rows.pop()
    (excerpt,) = answer["excerpts"]
    k = excerpt["end"]
    assert answer["truncated"] and excerpt["start"] == 1 and k < len(rows)
    assert excerpt["text"] == "\n".join(rows[:k])
    shown = sum(len(r) + 1 for r in rows[:k])
    assert shown <= LIMITS["source_chars"] < shown + len(rows[k]) + 1, (shown, len(rows[k]))


@pytest.mark.parametrize("ending", ["\n", ""])
def test_a_program_of_exactly_64000_characters_comes_whole_and_one_more_does_not(workspace, ending):
    """Up to 64,000 characters means 64,000 itself, with or without a newline at the end, on three routes."""
    from pathlib import Path

    text = _program("edge", 63_000).rstrip("\n")
    text += "\n# " + "w" * (64_000 - len(text) - 3 - len(ending)) + ending
    assert len(text) == 64_000
    Path("programs/edge.gw.py").write_text(text, encoding="utf-8", newline="\n")
    answer = every_route("source", program="programs/edge.gw.py")
    (excerpt,) = answer["excerpts"]
    assert not answer["truncated"] and excerpt["start"] == 1 and excerpt["end"] == answer["lines"]
    assert excerpt["text"] + ending == text
    longer = text.rstrip("\n") + "w" + ending  # one character more
    Path("programs/edge.gw.py").write_text(longer, encoding="utf-8", newline="\n")
    _cut_whole_read_is_exact(every_route("source", program="programs/edge.gw.py"), longer)


def test_a_cut_whole_read_gives_every_line_that_fits_and_where_to_read_on(workspace):
    from pathlib import Path

    text = _program("long", 90_000)
    Path("programs/long.gw.py").write_text(text, encoding="utf-8", newline="\n")
    answer = every_route("source", program="programs/long.gw.py")
    _cut_whole_read_is_exact(answer, text)
    end = answer["excerpts"][0]["end"]
    assert f"read on from line {end + 1}" in greenware.source(program="programs/long.gw.py").text()


EDGE = '''from greenware import Asset, box

PARAMS = {"n": 40}


def build(p):
    a = Asset("edge")
    a.material("grey", base_color=(0.5, 0.5, 0.5))
    for i in range(int(p.n)):
        group = ("cabinet_door_panel_with_a_long_descriptive_name_" + "x" * 50)[:48] + f"{i:02d}"
        point = ("handle_mount_point_with_a_long_descriptive_name_" + "x" * 50)[:48] + f"{i:02d}"
        part = a.part(box(0.1 + 0.0137 * i, 0.1234, 0.0567), group=group, material="grey",
                      at=(0.2371 * i, 0.0413 * i - 0.731, 0.05 + 0.0173 * i), turn=(7.3 * i, 11.7 * i, 13.1 * i))
        a.attach(point, on=part, at=(0.0123, -0.0456, 0.0789))
    return a
'''


def _whole_size(built: dict) -> int:
    """The build report's characters with every row the full measure lists put back into its summary."""
    from greenware.measure import report

    full = greenware.measure(bundle=built["bundle"], detail="full").model_dump(mode="json")
    summary = {k: v for k, v in built["measures"].items() if not k.endswith("_not_shown")}
    summary["attachments"] = [{k: v for k, v in a.items() if k not in report.SUMMARY_LEAVES_OUT}
                              for a in full["attachments"]]
    summary["groups"] = full["groups"]
    return len(json.dumps({**built, "measures": summary}, separators=(",", ":"), ensure_ascii=False))


def test_a_report_that_fits_comes_whole_and_one_that_does_not_is_cut_near_the_limit(workspace):
    """At the edge of 32,000 characters, n groups and n attachment points: while the whole report fits, nothing is
    left out; one more of each and the report is cut, but to near the limit, not to a third of it. The measure's
    summary is the build's `measures` either way."""
    (workspace / "programs" / "edge.gw.py").write_text(EDGE, encoding="utf-8")
    fitted = cut = None
    for n in range(53, 64):
        text = mcp_text("build", program="programs/edge.gw.py", params={"n": n})
        built = json.loads(text)
        assert len(text) <= REPORT_CHARS
        assert greenware.measure(bundle=built["bundle"]).model_dump(mode="json") == built["measures"]
        left = {k: v for k, v in built["measures"].items() if k.endswith("_not_shown") and v}
        if not left:
            assert built["measures"]["attachments"] and len(built["measures"]["attachments"]) == n
            assert "rest" not in built["measures"]
            fitted = (n, len(text))
            continue
        # The JSON says how to read the rest, as the text does on each line it cuts.
        assert built["measures"]["rest"] == 'the summary left rows out: measure(bundle, detail="full") lists every one'
        cut = (n, len(text), _whole_size(built), left)
        break
    assert fitted and cut and cut[0] == fitted[0] + 1, (fitted, cut)
    n, size, whole, left = cut
    assert whole > REPORT_CHARS, cut  # it was cut only because it did not fit
    assert size > REPORT_CHARS - 1_000, cut  # and to near the limit: no row is longer than 1,000 characters
    assert fitted[1] > REPORT_CHARS - 1_500, fitted  # the last whole one is near the limit too
