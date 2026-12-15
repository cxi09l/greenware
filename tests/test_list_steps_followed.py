"""A next step for text given where a list is wanted, followed word for word, works (the fourth M1-23 review).

The rule: a step never echoes text it has not checked. It shows a list only when every item parses, fits the
argument's kind and is one the operation takes, where that is known before it runs. For unclear edits it shows how
to read the source. Other lists get an example. Every list argument comes from the operations table and is crossed
with text in many shapes. Each step is followed on the SDK, over MCP and on the command line. Also here: the third
M1-22 review's follow-ups for the command line's own list refusals."""
from __future__ import annotations

import inspect
import json
import re
import shlex
import shutil
from pathlib import Path

import pytest

from greenware.ops.table import LIST_EXAMPLES, _hints, _item_kinds, load_all
from test_next_steps import FIVE, TRAY, followed, list_parameters

PROGRAMS = Path(__file__).resolve().parent / "programs"


def shapes(op_name: str, name: str) -> list[tuple[str, str]]:
    """(shape, text) for one list argument, made from the table's own example of it, so a new list argument is
    covered without a hand-kept list."""
    example = LIST_EXAMPLES[name]
    if dict in _item_kinds(_hints(load_all()[op_name].fn)[name]):
        one = json.dumps(example[0])
        return [("JSON object", one), ("JSON list", json.dumps(example)), ("commas", f"{one}, {one}"),
                ("quoted object", f"'{one}'"), ("unknown keys", '{"a": 1}'), ("nan", "nan"), ("inf", "inf"),
                ("1e400", "1e400"), ("true", "true"), ("a word", "nope")]
    texts = [str(v) for v in example]
    found = [("spaced", " ".join(texts)), ("commas", ", ".join(texts)), ("loose list", "[" + ", ".join(texts) + "]"),
             ("JSON list", json.dumps(example)), ("quoted items", " ".join(f"'{t}'" for t in texts)),
             ("double-quoted items", ", ".join(f'"{t}"' for t in texts)), ("JSON object", '{"a": 1}'),
             ("nan", "nan"), ("inf", "inf"), ("1e400", "1e400"), ("true", "true"), ("a word", "nope")]
    if _item_kinds(_hints(load_all()[op_name].fn)[name]) <= {int, float}:
        found += [("units", " ".join(f"{t}m" for t in texts)), ("inf beside a number", f"inf, {texts[0]}"),
                  ("JSON true", "[true]")]
    return found


REVIEWED = [("discover", "ids", "kind:box kind:sweep"), ("discover", "ids", "[kind:box, kind:sweep]"),
            ("matrix", "engines", "blender three"), ("sheet", "sides", "front left"), ("measure", "gap", "body handle"),
            ("sheet", "values", "part normal"), ("sheet", "parts", "lid body")]

def cases():
    found = []
    for op_name, name in list_parameters():
        for shape, text in shapes(op_name, name):
            found.append(pytest.param(op_name, name, text, id=f"{op_name}-{name}-{shape}"))
    found += [pytest.param(op_name, name, text, id=f"reviewed-{op_name}-{name}-{text}") for op_name, name, text in REVIEWED]
    return found


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    """A workspace with the crate and the tray built, kept for the module; no engine can start in it."""
    from helpers.three_ways import sdk

    ws = tmp_path_factory.mktemp("followed")
    shutil.copytree(PROGRAMS, ws / "programs")
    (ws / "programs" / "tray.gw.py").write_text(TRAY, encoding="utf-8")
    (ws / ".greenware").mkdir()
    (ws / ".greenware" / "workspace.json").write_text('{"greenware": "workspace-1", "name": "t"}\n', encoding="utf-8")
    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(ws)
        for variable in (*FIVE, "GREENWARE_ROBLOX"):
            mp.setenv(variable, str(ws / "no-engine"))
        crate, tray = sdk("build", program="programs/crate.gw.py"), sdk("build", program="programs/tray.gw.py")
        assert "error" not in crate and "error" not in tray, (crate, tray)
        yield {"ws": ws, "bundle": crate["bundle"], "tray": tray["source"], "done": {}}


def real_arguments(place, op_name: str, name: str) -> dict:
    real = {"bundle": place["bundle"], "program": "programs/tray.gw.py", "base": place["tray"]}
    given = {p.name: real[p.name] for p in inspect.signature(load_all()[op_name].fn).parameters.values()
             if p.default is inspect.Parameter.empty and p.name in real}
    if op_name == "picture" and name in ("grid", "overlays", "parts"):
        given["kind"] = "parts" if name == "parts" else "sides"
    if op_name == "init":  # a workspace is made once: each call gets a folder of its own
        place["made"] = place.get("made", 0) + 1
        given["path"] = f"made-{place['made']}"
    return given


def follow(place, route: str, op_name: str, name: str, value: list) -> dict:
    """The answer to the step followed, once per route and list: drawing is slow."""
    from helpers.three_ways import cli, mcp, sdk

    key = (route, op_name, name, json.dumps(value))
    if key not in place["done"]:
        given = {**real_arguments(place, op_name, name), name: value}
        place["done"][key] = {"sdk": sdk, "mcp": mcp, "cli": cli}[route](op_name, **given)
    return place["done"][key]


def works(op_name: str, name: str, value: list, answer: dict) -> bool:
    """The followed call ran: matrix gets past its arguments to each engine (none is set up here), the rest answer."""
    if op_name == "matrix":
        return [e["engine"] for e in answer.get("engines", [])] == value
    if op_name == "discover":
        return answer.get("unknown") == []
    if op_name == "edit" and len(value) > 1 and value[0] == value[1]:
        # The same replacement twice: the list is taken, and the second finds its old text gone, as it should.
        return answer.get("error", {}).get("code") == "EDIT_NOT_FOUND" and "replacement 2" in answer["error"]["message"]
    return "error" not in answer


@pytest.mark.parametrize("op_name, name, text", cases())
def test_a_step_for_text_given_for_a_list_works_when_followed(place, op_name, name, text):
    from helpers.three_ways import mcp, sdk

    given = real_arguments(place, op_name, name)
    refused = sdk(op_name, **given, **{name: text})
    assert refused["error"]["code"] == "BAD_ARGUMENT" and "and got the text" in refused["error"]["message"], refused
    assert mcp(op_name, **given, **{name: text}) == refused
    step = refused["error"]["next"]
    if op_name == "edit":
        from helpers.three_ways import cli

        path = place["ws"] / given["program"]
        path.write_bytes(TRAY.encode())
        example = LIST_EXAMPLES[name]
        one = json.dumps(example[0])
        edits = {one: example, json.dumps(example): example, f"{one}, {one}": example * 2}
        if text not in edits:
            program = source_from_step(step)
            assert program == given["program"]
            for read in (sdk, mcp, cli):
                assert read("source", program=program)["excerpts"][0]["text"] == TRAY.rstrip("\n")
                assert path.read_bytes() == TRAY.encode()
            return
        assert step.startswith("pass a list: "), step
        value = followed(step, name)
        assert value == edits[text]
        for route in ("sdk", "mcp", "cli"):
            path.write_bytes(TRAY.encode())
            answer = {"sdk": sdk, "mcp": mcp, "cli": cli}[route]("edit", **given, replacements=value)
            assert works(op_name, name, value, answer), (route, text, step, answer)
            expected = TRAY if len(value) > 1 else TRAY.replace("0.30", "0.34")
            assert path.read_bytes() == expected.encode()
        return
    assert step.startswith("pass a list: ") or step.startswith(f"give {name} "), step
    value = followed(step, name)
    # No number that is not finite, and no True or False offered as a number, is ever in a step.
    assert "nan" not in step.split(f"{name}=")[1].split("]")[0] and "inf" not in step.split(f"{name}=")[1].split("]")[0]
    assert not any(isinstance(v, bool) for v in value), step
    for route in ("sdk", "mcp", "cli"):
        answer = follow(place, route, op_name, name, value)
        assert works(op_name, name, value, answer), (route, text, step, answer)


def test_every_list_argument_has_shapes_and_the_reviewed_calls_are_cases():
    ids = {p.id for p in cases()}
    for op_name, name in list_parameters():
        assert any(i.startswith(f"{op_name}-{name}-") for i in ids), (op_name, name)
    assert sum(i.startswith("reviewed-") for i in ids) == 7


def test_a_step_never_shows_a_list_of_items_the_operation_would_refuse(place):
    """Each item is checked, not the text: an id the catalogue lacks, a group the bundle lacks, a view's unknown key."""
    import greenware
    from greenware.errors import GreenwareError

    def step(op, **kw) -> str:
        with pytest.raises(GreenwareError) as refused:
            getattr(greenware, op)(**kw)
        return refused.value.next

    assert step("discover", ids="kind:box nope").startswith("give ids a list of text, for example ")
    assert step("sheet", bundle=place["bundle"], parts="lid nope").startswith("give parts ")
    assert step("sheet", bundle=place["bundle"], values="nope").startswith("give values ")
    assert step("measure", bundle=place["bundle"], gap="lid body").startswith("give gap ")  # lid is two parts
    assert step("measure", bundle=place["bundle"], gap="body").startswith("give gap ")  # a gap is two parts
    assert step("picture", bundle=place["bundle"], views='{"a": 1}').startswith("give views ")
    assert step("sheet", bundle=place["bundle"], parts="lid 0") == "pass a list: parts=['lid', 0]"



def test_true_is_not_a_distance_on_any_route(place):
    from helpers.three_ways import mcp, sdk

    refused = sdk("sheet", bundle=place["bundle"], distances=[True])
    assert refused["error"]["code"] == "BAD_ARGUMENT" and "distances takes a list of numbers" in refused["error"]["message"]
    assert mcp("sheet", bundle=place["bundle"], distances=[True]) == refused
    assert "distances=[1.5, 3]" in refused["error"]["next"]


# The third M1-22 review's follow-ups: the command line's own refusals of lists.

def offered_lines(step: str, flag: str) -> list[str]:
    """Every command-line fragment a step offers for the flag: `as in --ids a b`, `for example --x 1 3 or --x 1,3`."""
    found = re.findall(rf"(?:as in|for example) ({re.escape(flag)} .+?)(?:, or paste| on the command line|$)", step)
    return [line for text in found for line in text.split(" or ")]


@pytest.mark.parametrize("argv, wanted", [
    (["--ids", '["kind:box"]', "api:levels"], ["kind:box", "api:levels"]),
    (["--ids", '[["kind:box"]]'], ["kind:box"]),
    (["--ids", "[kind:box, api:levels]"], ["kind:box", "api:levels"]),
    (["--ids", "[kind:box,", "api:levels]"], ["kind:box", "api:levels"]),
    (["--ids", "[nope]"], None),
], ids=["quoted beside bare", "nested", "unquoted", "split", "unknown id"])
def test_every_line_the_bracket_refusal_offers_works(place, argv, wanted, capsys):
    from greenware.ops import cli

    assert cli.main(["discover", *argv, "--json"]) == cli.EXIT_FAILURE
    error = json.loads(capsys.readouterr().out)["error"]
    assert "has no brackets" in error["message"], error
    lines = offered_lines(error["next"], "--ids")
    assert len(lines) == (2 if wanted else 1), error["next"]
    for line in lines:
        assert cli.main(["discover", *shlex.split(line), "--json"]) == 0, line
        answer = json.loads(capsys.readouterr().out)
        assert answer["unknown"] == [], (line, answer)
        if wanted:
            assert [e["id"] for e in answer["entries"]] == wanted, line


def test_a_bracket_refusal_of_numbers_offers_only_numbers(place, monkeypatch, capsys):
    from greenware.ops import cli

    seen = []
    monkeypatch.setattr(cli, "_run", lambda fn, as_json, kwargs: seen.append(kwargs) or 0)
    for argv, wanted in ((["[2,", "5]"], [2.0, 5.0]), (["[nan]"], None), (["[1e400]"], None)):
        assert cli.main(["sheet", "--bundle", place["bundle"], "--distances", *argv, "--json"]) == cli.EXIT_FAILURE
        step = json.loads(capsys.readouterr().out)["error"]["next"]
        lines = offered_lines(step, "--distances")
        assert lines and all("nan" not in line and "inf" not in line for line in lines), step
        for line in lines:
            assert cli.main(["sheet", "--bundle", place["bundle"], *shlex.split(line)]) == 0, line
            got = seen[-1]["distances"]
            assert got == wanted if wanted else all(isinstance(d, float) and 0 < d < 1e3 for d in got), (line, got)


def test_an_empty_json_list_beside_objects_is_refused(place, monkeypatch, capsys):
    from greenware.ops import cli

    seen = []
    monkeypatch.setattr(cli, "_run", lambda fn, as_json, kwargs: seen.append(kwargs) or 0)
    view = '{"at": "lid", "fit": true}'
    for argv in ([view, "[]"], ["[]", view], [view, "--views", "[]"]):
        assert cli.main(["picture", "--bundle", place["bundle"], "--views", *argv, "--json"]) == cli.EXIT_FAILURE, argv
        error = json.loads(capsys.readouterr().out)["error"]
        assert "an empty value in views" in error["message"] and "unset shell variable" in error["next"], error
    assert seen == []


@pytest.mark.parametrize("pasted, sdk_value", [('[" "]', [" "]), ("['']", [""]), ('["kind:box", " "]', ["kind:box", " "])])
def test_a_pasted_list_holding_a_blank_gets_the_sdks_words(place, pasted, sdk_value, capsys):
    from helpers.three_ways import sdk

    from greenware.ops import cli

    assert cli.main(["discover", "--ids", pasted, "--json"]) == cli.EXIT_FAILURE
    assert json.loads(capsys.readouterr().out) == sdk("discover", ids=sdk_value)


def test_the_object_refusals_line_runs_as_printed(place, monkeypatch, capsys):
    """The line had `--bundle <bundle>`, which bash reads as a redirect. It now holds what was given, quoted."""
    from greenware.ops import cli

    seen = []
    monkeypatch.setattr(cli, "_run", lambda fn, as_json, kwargs: seen.append(kwargs) or 0)
    for bundle in (place["bundle"], "out/my crate"):
        assert cli.main(["picture", "--bundle", bundle, "--views", "nope", "--json"]) == cli.EXIT_FAILURE
        step = json.loads(capsys.readouterr().out)["error"]["next"]
        line = step.split("as in ", 1)[1].split(" (bash and PowerShell 7)")[0]
        assert "<" not in line and ">" not in line, line
        words = shlex.split(line)
        assert words[:2] == ["greenware", "picture"] and bundle in words, line
        assert cli.main(words[1:]) == 0 and seen[-1]["bundle"] == bundle and isinstance(seen[-1]["views"][0], dict)
    # The real operation, as printed, on the real bundle.
    monkeypatch.undo()
    monkeypatch.chdir(place["ws"])
    assert cli.main(["picture", "--bundle", place["bundle"], "--views", "nope", "--json"]) == cli.EXIT_FAILURE
    line = json.loads(capsys.readouterr().out)["error"]["next"].split("as in ", 1)[1].split(" (bash")[0]
    assert cli.main([*shlex.split(line)[1:], "--json"]) == 0, line


def test_the_skills_checker_flags_option_names_only_after_a_list_option():
    import importlib.util

    from greenware.ops import cli

    path = Path(__file__).resolve().parents[1] / "scripts" / "check_skills.py"
    spec = importlib.util.spec_from_file_location("check_skills_lists", path)
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    app = cli.app()
    # After an option of one value, a word that is an option's name is that value.
    assert checker.command_error("""greenware picture --bundle out/x --name views --views '{"at": "lid"}'""", app) is None
    assert checker.command_error("greenware discover --ids kind:box --query ids", app) is None
    # After a list option it is flagged, even where it could be a group called level: a skill's line is read one way.
    assert "--gap takes 'level'" in checker.command_error("greenware measure --bundle out/x --gap body level", app)


def test_matrix_refuses_an_empty_list_of_engines_past_the_table(place, monkeypatch):
    """Only a list left out means every engine. The table refuses [] first; this holds matrix's own guard."""
    import importlib

    from greenware.bundle.read import open_bundle
    from greenware.errors import GreenwareError

    matrix_op = importlib.import_module("greenware.ops.matrix")
    engine_run = importlib.import_module("greenware.matrix.run")
    monkeypatch.setattr(engine_run, "run_engine", lambda *a, **k: (_ for _ in ()).throw(AssertionError("an engine")))
    with open_bundle(place["bundle"]) as b, pytest.raises(GreenwareError) as refused:
        matrix_op._matrix(b, [])
    assert refused.value.message == "matrix was given an empty list for engines", refused.value.message


def test_each_correction_runs_on_the_bundle_that_was_given(place):
    """The tray has one part. No example may depend on a group or a second part it does not have."""
    import asyncio
    import os
    import sys

    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport
    from helpers.three_ways import cli, sdk
    from greenware.view.asks import MAX_VIEWS

    cases = {
        ("sheet", "distances"): ["0, 2", "-0.5 2", " ".join(["1"] * 65)],
        ("sheet", "parts"): ["not-a-group", json.dumps([0] * 65)],
        ("sheet", "sides"): ["front unknown"],
        ("sheet", "values"): ["unknown"],
        ("picture", "views"): ['{"label":"front"}', '{"at":"top"}', '{"at":"body","distance":-1}',
                               '{"eye":[1,0,0],"target":[1,0,0]}',
                               json.dumps(LIST_EXAMPLES["views"] * (MAX_VIEWS + 1)),
                               json.dumps([dict(LIST_EXAMPLES["views"][0], size=1024)] * 3),
                               '{"at":"body","fit":true}'],
        ("measure", "gap"): ["body 0", "no-group", "0 0"],
        ("discover", "ids"): ["kind:box missing-id", "kind:box kind:sweep"],
        ("matrix", "engines"): ["blender unknown"],
    }

    async def run():
        transport = StdioTransport(command=sys.executable, args=["-m", "greenware", "mcp", "--workspace", str(place["ws"])],
                                   env=dict(os.environ))
        tested = set()
        async with Client(transport) as client:
            for (op, name), inputs in cases.items():
                given = {} if op == "discover" else {"bundle": "out/tray"}
                for text in inputs:
                    bad = {**given, name: text}
                    expected = sdk(op, **bad)
                    refused = await client.call_tool(op, bad, raise_on_error=False)
                    assert refused.is_error and json.loads(refused.content[0].text) == expected
                    step = expected["error"]["next"]
                    if op == "measure":
                        assert "leave" in step and "gap" in step and "gap=[" not in step, step
                        fixed = given
                    else:
                        fixed = {**given, name: followed(step, name)}
                    if text == "kind:box kind:sweep":
                        assert fixed[name] == ["kind:box", "kind:sweep"]
                    if text == '{"at":"body","fit":true}':
                        assert fixed[name] == [{"at": "body", "fit": True}]
                    key = op, json.dumps(fixed)
                    if key in tested:
                        continue
                    tested.add(key)
                    reply = await client.call_tool(op, fixed, raise_on_error=False)
                    for answer in (sdk(op, **fixed), cli(op, **fixed), json.loads(reply.content[0].text)):
                        assert "error" not in answer and not answer.get("unknown"), (op, text, step, answer)
                        if op == "matrix":
                            assert [r["engine"] for r in answer["engines"]] == fixed[name]
    asyncio.run(run())


@pytest.mark.parametrize("shell", ["bash", "pwsh"])
def test_the_printed_command_preserves_the_bundle_path_in_the_named_shell(place, shell):
    import os
    import subprocess
    import sys

    from helpers.three_ways import cli

    if shell == "bash" and os.name == "nt":
        git_shell = subprocess.check_output(["git", "var", "GIT_SHELL_PATH"], text=True).strip()
        executable = str(Path(git_shell).with_name("bash.exe"))
    else:
        executable = shutil.which(shell)
    if executable is None and shell == "pwsh" and os.name != "nt":
        pytest.skip("the Windows run checks PowerShell")
    assert executable, f"{shell} is needed to run its printed example"
    bundle = "out/author's tray"
    shutil.copytree("out/tray", bundle, dirs_exist_ok=True)
    step = cli("picture", bundle=bundle, views="nope")["error"]["next"]
    shell_name = "PowerShell 7" if shell == "pwsh" else "bash"
    commands = re.findall(r"(greenware picture .+?) \((bash and PowerShell 7|bash|PowerShell 7)\)", step)
    line = next(line for line, label in commands if shell_name in label)
    env = {**os.environ, "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]}
    flags = ["-NoProfile", "-NonInteractive", "-Command"] if shell == "pwsh" else ["-c"]
    ran = subprocess.run([executable, *flags, line + " --json"], cwd=place["ws"], env=env,
                         capture_output=True, text=True, timeout=120)
    assert ran.returncode == 0, (line, ran.stdout, ran.stderr)
    assert json.loads(ran.stdout)["asset"] == "tray"


def test_cli_bracketed_and_empty_lists_give_examples_for_the_current_asset(place, capsys):
    from greenware.ops import cli

    for bad in (["--parts", "[not-a-part]"], ["--parts"], ["--parts", "body", "--parts"]):
        assert cli.main(["sheet", "--bundle", "out/tray", *bad, "--json"]) == cli.EXIT_FAILURE
        step = json.loads(capsys.readouterr().out)["error"]["next"]
        fragment, = offered_lines(step, "--parts")
        assert cli.main(["sheet", "--bundle", "out/tray", *shlex.split(fragment), "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["asset"] == "tray"
    for bad in (["--gap", "[body,", "0]"], ["--gap"], ["--gap", "--gap", "body"]):
        assert cli.main(["measure", "--bundle", "out/tray", *bad, "--json"]) == cli.EXIT_FAILURE
        step = json.loads(capsys.readouterr().out)["error"]["next"]
        assert "leave out gap" in step and "gap=[" not in step
        assert cli.main(["measure", "--bundle", "out/tray", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["asset"] == "tray"


EDIT_PROGRAM = '''from greenware import Asset, box

def build(p):
    a = Asset("feet")
    a.part(box(0.52, 0.11, 0.07), group="crosspiece", material="wood")
    a.part(box(0.30, 0.08, 0.04), group="tab", material="wood")
    # author's "left" mark
    # author's "left" mark
    return a
'''
WIDTH_EDIT = {"old": "0.52", "new": "0.51"}
NEW_MARK = r"""maker's “right” mark \parts\$tab"""
ORDERED_EDITS = [WIDTH_EDIT, {"old": "0.51", "new": "0.49"},
                 {"old": """author's "left" mark""", "new": NEW_MARK, "all": True}]
EDIT_CASES = [
    pytest.param([WIDTH_EDIT], EDIT_PROGRAM.replace("0.52", "0.51"), id="one-dictionary"),
    pytest.param(ORDERED_EDITS, EDIT_PROGRAM.replace("0.52", "0.49").replace("""author's "left" mark""", NEW_MARK),
                 id="ordered-list"),
]
UNCLEAR_EDITS = [
    pytest.param(repr({"old": "width\r\n", "new": "width\n"}), id="same-after-line-normalization"),
    pytest.param("{'old':'0.52','new':'0.51','old':'0.30','new':'0.34'}", id="repeated-python-fields"),
    pytest.param('[{"old":"0.52","new":"0.51","old":"0.30","new":"0.34"}]', id="repeated-json-fields"),
    pytest.param("{bad", id="truncated"),
    pytest.param(repr({"old": "0.52"}), id="missing-new"),
    pytest.param(repr([WIDTH_EDIT, {"old": "0.30"}]), id="partly-readable"),
    pytest.param("", id="empty-text"),
    pytest.param([], id="empty-list"),
    pytest.param([None], id="wrong-item-type"),
    pytest.param([WIDTH_EDIT, {"old": "0.30"}], id="incomplete-item-after-valid-edit"),
    pytest.param([{"old": "", "new": "0.51"}], id="empty-old-text"),
    pytest.param([{"old": "0.52", "new": "0.52"}], id="unchanged-text"),
]


def source_from_step(step):
    import ast

    call = ast.parse(step.split("Read the program with ", 1)[1].split(" or greenware source ", 1)[0], mode="eval").body
    assert isinstance(call, ast.Call) and call.func.id == "source" and not call.args
    keyword, = call.keywords
    assert keyword.arg == "program"
    assert "greenware edit" not in step and "0.34" not in step
    return ast.literal_eval(keyword.value)


@pytest.fixture
def edit_program(place):
    from helpers.three_ways import sdk

    path = Path("programs") / "author's parts" / "feet.gw.py"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(EDIT_PROGRAM.encode())
    build = sdk("build", program=str(path))
    assert "error" not in build, build
    return path, {"program": str(path), "base": build["source"]}


@pytest.mark.parametrize("edits, expected", EDIT_CASES)
def test_pasted_edit_followed_on_sdk_and_stdio(place, edit_program, edits, expected):
    import asyncio
    import os
    import sys

    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport
    from helpers.three_ways import sdk

    path, given = edit_program
    pasted = repr(edits[0] if len(edits) == 1 else edits)
    refused = sdk("edit", **given, replacements=pasted)
    assert refused["error"]["code"] == "BAD_ARGUMENT"
    assert path.read_bytes() == EDIT_PROGRAM.encode()
    corrected = followed(refused["error"]["next"], "replacements")
    result = sdk("edit", **given, replacements=corrected)
    assert "error" not in result, result
    assert path.read_bytes() == expected.encode()
    path.write_bytes(EDIT_PROGRAM.encode())

    async def run():
        transport = StdioTransport(command=sys.executable, args=["-m", "greenware", "mcp", "--workspace", str(place["ws"])],
                                   env=dict(os.environ))
        async with Client(transport) as client:
            first = await client.call_tool("edit", {**given, "replacements": pasted}, raise_on_error=False)
            assert first.is_error and json.loads(first.content[0].text) == refused
            assert path.read_bytes() == EDIT_PROGRAM.encode()
            edits_to_apply = followed(json.loads(first.content[0].text)["error"]["next"], "replacements")
            result = await client.call_tool("edit", {**given, "replacements": edits_to_apply}, raise_on_error=False)
            assert not result.is_error, result.content[0].text
            assert path.read_bytes() == expected.encode()

    asyncio.run(run())


@pytest.mark.parametrize("shell", ["bash", "pwsh"])
@pytest.mark.parametrize("edits, expected", EDIT_CASES + [
    pytest.param(case.values[0], EDIT_PROGRAM, id=case.id) for case in UNCLEAR_EDITS
])
def test_pasted_edit_followed_in_the_named_shell(edit_program, edits, expected, shell):
    import os
    import subprocess
    import sys

    from test_cli_lists import by_cli

    if os.name == "nt" and shell == "bash":
        git_shell = subprocess.check_output(["git", "var", "GIT_SHELL_PATH"], text=True).strip()
        executable = str(Path(git_shell).with_name("bash.exe"))
    else:
        executable = shutil.which(shell)
    if os.name != "nt" and shell == "pwsh" and not executable:
        pytest.skip("the Windows run checks PowerShell")
    assert executable
    path, given = edit_program
    source_only = expected == EDIT_PROGRAM
    if isinstance(edits, str):
        pasted = edits
    elif source_only:
        pasted = json.dumps(edits)
    else:
        pasted = repr(edits[0] if len(edits) == 1 else edits)
    refused = by_cli("edit", "--program", given["program"], "--base", given["base"], "--replacements", pasted)
    assert refused["error"]["code"] == "BAD_ARGUMENT" and path.read_bytes() == EDIT_PROGRAM.encode()
    shell_name = "PowerShell 7" if shell == "pwsh" else "bash"
    operation = "source" if source_only else "edit"
    if operation == "source":
        assert Path(source_from_step(refused["error"]["next"])) == path
    lines = re.findall(rf"(greenware {operation} .+?) \((bash and PowerShell 7|bash|PowerShell 7)\)", refused["error"]["next"])
    line, = [line for line, label in lines if shell_name in label]
    command = line + " --json"
    # Feed Bash the line as pasted. The Windows launcher can change escapes in a complex -c argument.
    flags = ["-NoProfile", "-NonInteractive", "-Command", command] if shell == "pwsh" else ["-s"]
    pasted_line = None if shell == "pwsh" else command + "\n"
    env = {**os.environ, "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]}
    ran = subprocess.run([executable, *flags], input=pasted_line, env=env, text=True, encoding="utf-8",
                         capture_output=True, timeout=120)
    assert ran.returncode == 0, (line, ran.stdout, ran.stderr)
    if operation == "source":
        assert json.loads(ran.stdout)["excerpts"][0]["text"] == EDIT_PROGRAM.rstrip("\n")
    assert path.read_bytes() == expected.encode(), line


@pytest.mark.parametrize("pasted", UNCLEAR_EDITS)
def test_unclear_edit_followed_on_sdk_and_stdio(place, edit_program, pasted):
    import asyncio
    import os
    import sys

    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport
    from helpers.three_ways import sdk

    path, given = edit_program
    refused = sdk("edit", **given, replacements=pasted)
    assert refused["error"]["code"] == "BAD_ARGUMENT"
    program = source_from_step(refused["error"]["next"])
    assert Path(program) == path
    assert sdk("source", program=program)["excerpts"][0]["text"] == EDIT_PROGRAM.rstrip("\n")
    assert path.read_bytes() == EDIT_PROGRAM.encode()

    async def run():
        transport = StdioTransport(command=sys.executable, args=["-m", "greenware", "mcp", "--workspace", str(place["ws"])],
                                   env=dict(os.environ))
        async with Client(transport) as client:
            first = await client.call_tool("edit", {**given, "replacements": pasted}, raise_on_error=False)
            assert first.is_error and json.loads(first.content[0].text) == refused
            program = source_from_step(json.loads(first.content[0].text)["error"]["next"])
            source = await client.call_tool("source", {"program": program}, raise_on_error=False)
            assert not source.is_error
            assert json.loads(source.content[0].text)["excerpts"][0]["text"] == EDIT_PROGRAM.rstrip("\n")
            assert path.read_bytes() == EDIT_PROGRAM.encode()

    asyncio.run(run())
