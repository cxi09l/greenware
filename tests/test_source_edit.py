"""M0-21: `source` and `edit`, and the revisions every build keeps.

Every build keeps its program, parameters and local inputs under its source id in .greenware/revisions/.
`source` returns a bounded part of a program, found by search. `edit` makes exact replacements from a named
source id, builds, and returns the new source id with the report; it refuses if the program has changed since
that source id. Each answer is the same through the SDK, the CLI and MCP (spec: The agent toolchain)."""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest

from greenware.bundle.ids import normalise_text
from greenware.record.limits import LIMITS
from helpers.three_ways import _strip, cli, mcp, sdk, three_ways

BOX = "programs/box.gw.py"
WIDTH = {"old": '"width": 0.4', "new": '"width": 0.5'}
HEX64 = re.compile(r"[0-9a-f]{64}")


def _mark(root: Path) -> None:
    """Make root a workspace, as init does."""
    (root / ".greenware").mkdir(exist_ok=True)
    (root / ".greenware" / "workspace.json").write_text('{"greenware": "workspace-1", "name": "t"}\n',
                                                         encoding="utf-8")


@pytest.fixture
def workspace(workspace):
    """conftest's scratch folder of test programs, made a Greenware workspace as init makes one: revisions are
    kept only in a workspace."""
    _mark(workspace)
    return workspace


def _revisions(root: Path) -> Path:
    return root / ".greenware" / "revisions"


def _each_way(op: str, reset, **kw) -> dict:
    """An operation that changes the program, run three ways from the same start: reset puts the start back
    before each way. Returns the one answer, after checking all three agree."""
    answers = []
    for way in (sdk, cli, mcp):
        reset()
        answers.append(_strip(way(op, **kw)))
    a, b, c = answers
    assert a == b, f"SDK and CLI differ for {op}:\nSDK {a}\nCLI {b}"
    assert a == c, f"SDK and MCP differ for {op}:\nSDK {a}\nMCP {c}"
    return a


def _built(workspace: Path, program: str = BOX, **kw) -> str:
    return sdk("build", program=program, **kw)["source"]


def test_source_keeps_a_studys_settings_with_its_own_source_id(workspace):
    first = _built(workspace, params={"width": .45}, merge="group")
    second = _built(workspace, params={"width": .8}, out="studies")
    assert second != first
    original = (workspace / BOX).read_bytes()
    for path, revision, width, mode in [(BOX, second, .8, None),
                                        ("out/box/box.gw.py", first, .45, "group"),
                                        ("studies/box/box.gw.py", second, .8, "material")]:
        assert three_ways("source", program=path)["source"] == revision
        answer = three_ways("source", program=path, params=True)
        assert answer["source"] == revision and answer.get("merge") == mode
        values = {r["name"]: r["value"] for r in answer["params"]}
        assert values["width"] == width
    assert (workspace / BOX).read_bytes() == original
    # The edit operation still takes explicit overrides. Carry the inspected values to a fresh output.
    edited = sdk("edit", program=BOX, base=second, params=values, out="next",
                 replacements=[{"old": 'material="wood"', "new": 'material="metal"'}])
    assert edited["bounds"]["max"][0] - edited["bounds"]["min"][0] == pytest.approx(.8)
    assert sdk("source", program="out/box/box.gw.py", params=True)["source"] == first


@pytest.mark.parametrize("damaged", ["box.parts.json", "box.files.json"])
def test_inspecting_a_damaged_study_does_not_substitute_a_different_build(workspace, damaged):
    _built(workspace, params={"width": .5})
    _built(workspace, params={"width": .8}, out="studies")
    study = workspace / "studies/box"
    (study / damaged).unlink()
    answer = three_ways("source", program="studies/box/box.gw.py", params=True)
    assert answer["source"] is None and answer["params_read"].startswith("as written")
    assert all("value" not in r for r in answer["params"])


def test_source_reports_a_rebuilt_revision_as_the_latest(workspace):
    first = _built(workspace, params={"width": 0.4})
    second = _built(workspace, params={"width": 0.8})
    assert first != second and three_ways("source", program=BOX)["source"] == second
    metadata = _revisions(workspace) / first / "revision.json"
    original = metadata.read_bytes(), metadata.stat().st_mtime_ns
    assert _built(workspace, params={"width": 0.4}) == first
    assert three_ways("source", program=BOX)["source"] == first
    assert (metadata.read_bytes(), metadata.stat().st_mtime_ns) == original


def test_source_can_still_be_read_with_an_unreadable_inventory_or_revision(workspace):
    kept = _built(workspace)
    damaged = "[" * 4000 + "]" * 4000
    (workspace / "out/box/box.files.json").write_text(damaged, encoding="utf-8")
    (_revisions(workspace) / kept / "revision.json").write_text(damaged, encoding="utf-8")
    for program in (BOX, "out/box/box.gw.py"):
        answer = three_ways("source", program=program, params=True, find="def build")
        assert answer["source"] is None and answer["params_read"].startswith("as written")
        assert "def build" in answer["excerpts"][0]["text"]


# --- revisions --------------------------------------------------------------------------------------------


def test_every_build_keeps_its_revision_under_its_source_id(workspace):
    first = three_ways("build", program=BOX)
    folder = _revisions(workspace) / first["source"]
    text = normalise_text((workspace / BOX).read_text(encoding="utf-8"))
    assert (folder / "box.gw.py").read_text(encoding="utf-8") == text
    meta = json.loads((folder / "revision.json").read_text(encoding="utf-8"))
    assert meta["schema"] == "revision-1" and meta["source"] == first["source"] and meta["entry"] == "box.gw.py"
    assert meta["params"] == {"width": 0.4, "depth": 0.3, "height": 0.2}
    kept = (folder / "revision.json").stat().st_mtime_ns
    wider = three_ways("build", program=BOX, params={"width": 0.5})
    assert wider["source"] != first["source"]
    assert (folder / "revision.json").stat().st_mtime_ns == kept, "a kept revision is never written again"
    names = sorted(p.name for p in _revisions(workspace).iterdir())
    assert names == sorted([first["source"], wider["source"]]), "nothing but whole revisions, none half-written"
    assert json.loads((_revisions(workspace) / wider["source"] / "revision.json").read_text(encoding="utf-8")
                      )["params"]["width"] == 0.5


def test_a_revision_keeps_the_local_inputs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _mark(tmp_path)
    src = tmp_path / "programs"
    src.mkdir()
    (src / "prop.gw.py").write_text(
        "from greenware import Asset, box\nimport dimensions\n\n\ndef build(p):\n    a = Asset('prop')\n"
        "    a.part(box(dimensions.WIDTH, .2, .1), group='base', material='wood')\n    return a\n", encoding="utf-8")
    (src / "dimensions.py").write_bytes(b"WIDTH = .40\n")
    source = three_ways("build", program="programs/prop.gw.py")["source"]
    assert (_revisions(tmp_path) / source / "inputs" / "dimensions.py").read_bytes() == b"WIDTH = .40\n"
    # A changed input changes what the source id names, so an edit from it is refused.
    (src / "dimensions.py").write_bytes(b"WIDTH = .65\n")
    r = three_ways("edit", program="programs/prop.gw.py", base=source,
                   replacements=[{"old": "'base'", "new": "'body'"}])
    assert r["error"]["code"] == "PROGRAM_CHANGED", r


def test_outside_a_workspace_no_revision_is_kept(tmp_path, monkeypatch):
    """Revisions belong to a workspace: a program built anywhere else leaves nothing beside it, and a .greenware
    folder that is not a workspace, such as the one in the user's home that holds engine projects, takes none.
    `edit` there is refused, saying how to make a workspace; `source` reads but names no source id."""
    home = tmp_path / "home"
    (home / ".greenware" / "engine-projects").mkdir(parents=True)
    work = home / "work"
    (work / "programs").mkdir(parents=True)
    (work / BOX).write_text((Path(__file__).parent / BOX).read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.chdir(work)
    source = three_ways("build", program=BOX)["source"]
    assert not (work / "programs" / ".greenware").exists() and not (work / ".greenware").exists()
    assert sorted(p.name for p in (home / ".greenware").iterdir()) == ["engine-projects"]
    r = three_ways("edit", program=BOX, base=source, replacements=[WIDTH])
    assert r["error"]["code"] == "NO_WORKSPACE" and "init" in r["error"]["next"], r
    assert '"width": 0.4' in (work / BOX).read_text(encoding="utf-8")
    r = three_ways("source", program=BOX, find="width")
    assert r["source"] is None and r["matches"] == 2


# --- source -----------------------------------------------------------------------------------------------


def test_source_reads_around_each_match(workspace):
    program = "programs/cabinet.gw.py"
    built = _built(workspace, program)
    rows = normalise_text((workspace / program).read_text(encoding="utf-8")).split("\n")
    rows = rows[:-1] if rows[-1] == "" else rows
    want = [n for n, row in enumerate(rows, 1) if "material=" in row]
    assert len(want) >= 2
    r = three_ways("source", program=program, find="material=", around=1)
    assert r["source"] == built, "the source id to edit from"
    assert r["lines"] == len(rows) and r["matches"] == len(want) and r["found"] == want[:50]
    assert not r["truncated"]
    shown_lines = set()
    for ex in r["excerpts"]:
        assert ex["text"].split("\n") == rows[ex["start"] - 1:ex["end"]], "exact lines, as written"
        shown_lines |= set(range(ex["start"], ex["end"] + 1))
    assert shown_lines == {k for n in want for k in (n - 1, n, n + 1) if 1 <= k <= len(rows)}
    # The readable answer marks each matching line.
    from greenware.ops.source import source

    marked = [ln for ln in source(program=program, find="material=", around=1).text().split("\n") if ln[:1] == ">"]
    assert [int(ln[1:].split()[0]) for ln in marked] == want


def test_source_at_a_line_by_expression_or_across_lines(workspace):
    rows = (workspace / BOX).read_text(encoding="utf-8").split("\n")
    r = three_ways("source", program=BOX, line=4, around=1)
    assert [(e["start"], e["end"]) for e in r["excerpts"]] == [(3, 5)] and r["found"] == [] and r["matches"] == 0
    assert r["excerpts"][0]["text"] == "\n".join(rows[2:5])
    assert r["source"] is None, "this text has not been built"
    r = three_ways("source", program=BOX, find=r"def \w+\(p\)", regex=True, around=0)
    assert r["matches"] == 1 and r["excerpts"][0]["text"] == "def build(p):"
    r = three_ways("source", program=BOX, find="def build(p):\n    asset", around=0)
    assert r["matches"] == 1 and r["excerpts"][0]["end"] == r["excerpts"][0]["start"] + 1
    r = three_ways("source", program=BOX, find="no such text")
    assert (r["matches"], r["found"], r["excerpts"], r["truncated"]) == (0, [], [], False)


def test_source_refuses_unclear_questions(workspace):
    for kw, says in [({"find": "("}, "regular expression"), ({"find": "x", "line": 2}, "not both"),
                     ({"line": 99}, "not in the program"), ({"around": 51}, "around"), ({"find": ""}, "empty")]:
        regex = {"regex": True} if says == "regular expression" else {}
        r = three_ways("source", program=BOX, **kw, **regex)
        assert r["error"]["code"] == "BAD_ARGUMENT" and says in r["error"]["message"], (kw, r)


def test_source_never_returns_a_whole_long_program(workspace):
    body = (workspace / BOX).read_text(encoding="utf-8")
    long = workspace / "programs" / "long.gw.py"
    long.write_text(body.replace('Asset("box")', 'Asset("long")')
                    + "".join(f"# note {i}\n" for i in range(7000)), encoding="utf-8")
    r = three_ways("source", program="programs/long.gw.py")
    assert r["truncated"] and r["lines"] > 7000
    # Exactly the first lines that fit in the characters' limit, unbroken from line 1: the next would not fit.
    rows = long.read_text(encoding="utf-8").split("\n")[:-1]
    (whole,) = r["excerpts"]
    k = whole["end"]
    assert whole["start"] == 1 and whole["text"] == "\n".join(rows[:k])
    shown = sum(len(row) + 1 for row in rows[:k])
    assert shown <= LIMITS["source_chars"] < shown + len(rows[k]) + 1, (shown, k)
    r = three_ways("source", program="programs/long.gw.py", find="# note", around=0)
    assert r["truncated"] and r["matches"] == 7000 and len(r["found"]) == 50
    assert sum(e["end"] - e["start"] + 1 for e in r["excerpts"]) == LIMITS["source_lines"]
    # One very long line is cut at the character bound too.
    wide = workspace / "programs" / "wide.gw.py"
    wide.write_text(body.replace('Asset("box")', 'Asset("wide")') + "# " + "x" * 70_000 + "\n", encoding="utf-8")
    r = three_ways("source", program="programs/wide.gw.py", find="# xxx")
    assert r["truncated"]
    assert sum(len(e["text"]) for e in r["excerpts"]) <= LIMITS["source_chars"]


# --- edit -------------------------------------------------------------------------------------------------


def test_edit_from_a_source_id_builds_and_returns_the_new_one(workspace):
    path = workspace / BOX
    start = path.read_bytes()
    base = _built(workspace)

    def reset():
        path.write_bytes(start)

    r = _each_way("edit", reset, program=BOX, base=base, replacements=[WIDTH])
    assert r["base"] == base and r["replaced"] == 1 and HEX64.fullmatch(r["source"]) and r["source"] != base
    assert r["bounds"]["max"][0] - r["bounds"]["min"][0] == pytest.approx(0.5)
    edited = path.read_text(encoding="utf-8")
    assert '"width": 0.5' in edited and edited == start.decode("utf-8").replace('"width": 0.4', '"width": 0.5')
    kept = _revisions(workspace) / r["source"] / "box.gw.py"
    assert kept.read_text(encoding="utf-8") == edited, "the edit's build keeps its revision"
    assert sdk("build", program=BOX)["source"] == r["source"], "the same source id as building the edited file"
    # The edit's report is the build's, with where it started.
    # r has been through _strip, which takes out the build's times.
    assert set(r) == set(sdk("build", program=BOX)) - {"timing_s"} | {"base", "replaced"}
    # Parameters, as for build.
    reset()
    taller = _each_way("edit", reset, program=BOX, base=base, replacements=[WIDTH], params={"height": 0.3})
    assert taller["bounds"]["max"][2] == pytest.approx(0.3) and taller["source"] != r["source"]


def test_each_edit_matches_once_or_every_time_when_asked(workspace):
    path = workspace / BOX
    start = path.read_bytes()
    base = _built(workspace)

    def reset():
        path.write_bytes(start)

    twice = {"old": "p.height", "new": "(p.height)"}
    r = _each_way("edit", reset, program=BOX, base=base, replacements=[twice])
    assert r["error"]["code"] == "EDIT_AMBIGUOUS" and "2 times" in r["error"]["message"], r
    assert '"all": true' in r["error"]["next"]
    assert path.read_bytes() == start
    r = _each_way("edit", reset, program=BOX, base=base, replacements=[{**twice, "all": True}])
    assert "error" not in r, r
    assert r["replaced"] == 2, "each place replaced is counted"
    assert path.read_text(encoding="utf-8").count("(p.height)") == 2


def test_an_edit_is_made_whole_or_not_at_all(workspace):
    path = workspace / BOX
    start = path.read_bytes()
    base = _built(workspace)
    cases = [
        ([WIDTH, {"old": "no such text", "new": "x"}], "EDIT_NOT_FOUND", "replacement 2"),
        ([WIDTH, {"old": '"width": 0.5', "new": '"width": 0.4'}], "NO_CHANGE", "as it was"),
        ([{"old": "box", "new": "box"}], "BAD_ARGUMENT", "replacement 1's new text is its old text"),
        ([{"old": "", "new": "x"}], "BAD_ARGUMENT", "no old text"),
        ([{"old_string": '"width": 0.4', "new_string": '"width": 0.5'}], "BAD_ARGUMENT", '{"old": text, "new": text}'),
        ([{**WIDTH, "all": "yes"}], "BAD_ARGUMENT", "replacement 1"),
        ([], "BAD_ARGUMENT", "empty"),
        ([WIDTH] * (LIMITS["edit_replacements"] + 1), "BAD_ARGUMENT", "replacements in one edit"),
    ]
    for replacements, code, says in cases:
        r = three_ways("edit", program=BOX, base=base, replacements=replacements)
        assert r["error"]["code"] == code and says in r["error"]["message"], (replacements, r)
        assert path.read_bytes() == start, "a refused edit changes nothing"
    r = three_ways("edit", program=BOX, base="0" * 64, replacements=[WIDTH])
    assert r["error"]["code"] == "NO_REVISION" and "build" in r["error"]["next"]
    r = three_ways("edit", program=BOX, base=base[:12], replacements=[WIDTH])
    assert r["error"]["code"] == "BAD_ARGUMENT" and "64" in r["error"]["message"]


def test_a_replacement_that_is_not_an_object_is_refused_every_way(workspace):
    """The SDK and the CLI refuse it with Greenware's answer; MCP's schema refuses it before the call."""
    base = _built(workspace)
    for way in (sdk, cli):
        r = way("edit", program=BOX, base=base, replacements=[None])
        assert r["error"]["code"] == "BAD_ARGUMENT" and "replacement 1" in r["error"]["message"], r

    async def call():
        from fastmcp import Client

        from greenware.ops.mcp import server

        async with Client(server()) as client:
            return await client.call_tool("edit", {"program": BOX, "base": base, "replacements": [None]},
                                          raise_on_error=False)

    assert asyncio.run(call()).is_error


def test_edit_refuses_a_program_changed_since_its_base(workspace):
    path = workspace / BOX
    base = _built(workspace)
    path.write_text(path.read_text(encoding="utf-8") + "# changed by hand\n", encoding="utf-8")
    changed = path.read_bytes()
    r = three_ways("edit", program=BOX, base=base, replacements=[WIDTH])
    assert r["error"]["code"] == "PROGRAM_CHANGED" and base[:8] in r["error"]["message"], r
    assert path.read_bytes() == changed


def test_a_failed_build_puts_the_program_back(workspace):
    path = workspace / BOX
    start = path.read_bytes()
    base = _built(workspace)
    broken = {"old": '    asset = Asset("box")', "new": '    asset = Asset("box")\n    raise ValueError("no box today")'}
    r = three_ways("edit", program=BOX, base=base, replacements=[broken])
    assert r["error"]["code"] == "PROGRAM_FAILED" and "no box today" in r["error"]["message"], r
    assert f"The edit was not kept: box.gw.py is back at {base[:8]}" in r["error"]["message"]
    assert path.read_bytes() == start
    assert "error" not in sdk("edit", program=BOX, base=base, replacements=[WIDTH]), "the base still holds"


def test_two_edits_branch_from_one_base(workspace):
    """Nothing is lost: the base's revision gives its text back, and a second edit branches from it."""
    path = workspace / BOX
    base = _built(workspace)
    wider = sdk("edit", program=BOX, base=base, replacements=[WIDTH])["source"]
    path.write_bytes((_revisions(workspace) / base / "box.gw.py").read_bytes())
    deeper = sdk("edit", program=BOX, base=base,
                 replacements=[{"old": '"depth": 0.3', "new": '"depth": 0.35'}])["source"]
    assert len({base, wider, deeper}) == 3
    a = (_revisions(workspace) / wider / "box.gw.py").read_text(encoding="utf-8")
    b = (_revisions(workspace) / deeper / "box.gw.py").read_text(encoding="utf-8")
    assert '"width": 0.5' in a and '"depth": 0.3,' in a
    assert '"width": 0.4' in b and '"depth": 0.35' in b


def test_a_damaged_revision_is_refused(workspace):
    base = _built(workspace)
    kept = _revisions(workspace) / base / "box.gw.py"
    kept.write_text(kept.read_text(encoding="utf-8") + "# altered\n", encoding="utf-8")
    r = three_ways("edit", program=BOX, base=base, replacements=[WIDTH])
    assert r["error"]["code"] == "REVISION_DAMAGED", r


def test_line_endings_and_byte_order_mark_are_kept(workspace):
    path = workspace / BOX
    lf = path.read_text(encoding="utf-8")
    base = _built(workspace)
    path.write_bytes(b"\xef\xbb\xbf" + lf.replace("\n", "\r\n").encode("utf-8"))
    assert _built(workspace) == base, "the source id reads the text, not its line endings"
    r = sdk("edit", program=BOX, base=base, replacements=[WIDTH])
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and raw.count(b"\r\n") == lf.count("\n") and b"\n" not in raw.replace(
        b"\r\n", b"")
    path.write_text(lf.replace('"width": 0.4', '"width": 0.5'), encoding="utf-8", newline="\n")
    assert _built(workspace) == r["source"]
