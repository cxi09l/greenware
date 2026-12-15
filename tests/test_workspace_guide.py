"""M1-46: the workspace tells the agent where it is.

`init` writes a short guide, AGENTS.md, with the skills, and for Claude Code a CLAUDE.md that imports it. Every path
and command the guide names is there in a fresh workspace; a guide file already there is left as it was, and the
answer says so, alike through the SDK, the CLI and MCP. `discover`'s capabilities answer names the workspace's root
and the installed version, alike on the three routes, and says plainly when there is no workspace."""
from __future__ import annotations

import asyncio
import builtins
import importlib
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import greenware
from greenware.guide import skill_names
from greenware.ops.init import HARNESSES
from greenware.ops.table import load_all
from helpers.three_ways import cli, mcp, sdk, three_ways

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_skills  # noqa: E402

# Where each harness reads the guide. AGENTS.md at the root for all; Claude Code reads CLAUDE.md instead when there
# is one, so it gets one that imports AGENTS.md. "skills only" is `init --skills` with no harness.
GUIDE_FILES = {"claude-code": ["AGENTS.md", "CLAUDE.md"], "codex": ["AGENTS.md"], "cursor": ["AGENTS.md"],
               "opencode": ["AGENTS.md"], "copilot": ["AGENTS.md"], "antigravity": ["AGENTS.md"], None: ["AGENTS.md"]}
CONFIG = {"claude-code": ".mcp.json", "codex": ".codex/config.toml", "cursor": ".cursor/mcp.json",
          "opencode": "opencode.json", "copilot": ".vscode/mcp.json", "antigravity": ".agents/mcp_config.json"}
# Operations the spec marks "not built yet": the guide must not offer them.
NOT_BUILT = ("describe", "save", "export", "remix", "importers", "update", "guide")


def _init(folder: str, harness: str | None) -> dict:
    return sdk("init", path=folder, harness=harness) if harness else sdk("init", path=folder, skills=True)


def _commands(text: str) -> list[str]:
    """Every command line the guide shows: `greenware ...` and `<python> -m greenware ...`."""
    found = check_skills.command_lines(text) + re.findall(r"`([^`\n]+ -m greenware [^`\n]+)`", text)
    return [line for line in found if "<" not in line]  # `greenware <operation>` is a pattern, not a command


@pytest.mark.parametrize("harness", [*HARNESSES, None], ids=[*HARNESSES, "skills only"])
def test_a_fresh_init_holds_the_guide_where_the_harness_reads_it(workspace, harness):
    res = _init("ws", harness)
    ws = workspace / "ws"
    wanted = GUIDE_FILES[harness]
    for name in wanted:
        assert name in res["files"] and (ws / name).is_file(), (harness, name)
    assert "CLAUDE.md" not in res["files"] or harness == "claude-code"
    assert "not_written" not in res
    if harness == "claude-code":
        assert (ws / "CLAUDE.md").read_bytes() == b"@AGENTS.md\n"
    # The guide follows the harness's configuration, and comes before the skills.
    first_skill = next(i for i, f in enumerate(res["files"]) if f.endswith("SKILL.md"))
    at = res["files"].index("AGENTS.md")
    assert at < first_skill and (harness is None or res["files"].index(CONFIG[harness]) < at)
    guide = (ws / "AGENTS.md").read_bytes()
    assert b"\r" not in guide and len(guide.decode("utf-8").splitlines()) <= 60


@pytest.mark.parametrize("harness", [*HARNESSES, None], ids=[*HARNESSES, "skills only"])
def test_every_path_command_and_operation_the_guide_names_exists(workspace, harness):
    _init("ws", harness)
    ws = workspace / "ws"
    text = (ws / "AGENTS.md").read_text(encoding="utf-8")
    quoted = re.findall(r"`([^`\n]+)`", text)
    # Paths: each one without a placeholder is in the fresh workspace.
    paths = [q for q in quoted if "/" in q and " " not in q and "<" not in q]
    assert {"programs/", "out/", ".greenware/", ".agents/skills/"} <= set(paths)
    for p in paths:
        assert (ws / p).exists(), (harness, p)
    # The skills it names are installed in every skill folder it names.
    roots = [p for p in paths if p.endswith("skills/")]
    named = [q for q in quoted if q.startswith("greenware-")]
    assert sorted(named) == sorted(skill_names())
    for r in roots:
        for s in named:
            assert (ws / r / s / "SKILL.md").is_file(), (r, s)
    # Operations: every bare word in backticks that is not a path, a skill or a field is a built operation.
    ops = set(load_all())
    words = {q for q in quoted if re.fullmatch(r"[a-z_]+", q)}
    assert words - ops <= {"greenware", "capabilities", "workspace", "root"}, words - ops  # the command, an argument, fields
    assert {"build", "sheet", "picture", "measure", "check", "matrix", "discover"} <= words
    for word in NOT_BUILT:
        assert not re.search(rf"`{word}`|greenware {word}\b", text), word
    # Commands: the command line accepts each one, and the one to start from really answers from this folder.
    commands = _commands(text)
    assert "greenware discover --capabilities" in commands and "greenware --help" in commands
    from greenware.ops import cli as gw_cli

    app = gw_cli.app()
    for line in commands:
        tokens = shlex.split(line)
        tokens = tokens[tokens.index("greenware"):]
        if tokens[1:] == ["--help"]:
            done = subprocess.run([sys.executable, "-m", "greenware", "--help"], cwd=ws, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace")
            assert done.returncode == 0 and "discover" in done.stdout
            continue
        assert check_skills.command_error(shlex.join(tokens), app) is None, line
    full = next(c for c in commands if " -m greenware " in c)
    done = subprocess.run([*shlex.split(full), "--json"], cwd=ws, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    assert done.returncode == 0, done.stderr
    answer = json.loads(done.stdout.strip().splitlines()[-1])
    assert answer["capabilities"]["workspace"]["root"] == ws.resolve().as_posix()


def test_no_guide_without_the_skills(workspace):
    assert "AGENTS.md" not in sdk("init", path="plain")["files"]
    assert not (workspace / "plain" / "AGENTS.md").exists()
    for harness in HARNESSES:
        res = sdk("init", path=f"no-skills-{harness}", harness=harness, skills=False)
        assert not {"AGENTS.md", "CLAUDE.md"} & set(res["files"]), harness


def _same(result: dict, folder: str) -> dict:
    return {k: v for k, v in result.items() if k not in ("workspace", "name")} | {"_": result["workspace"] == folder}


@pytest.mark.parametrize("existing", [["AGENTS.md"], ["CLAUDE.md"], ["AGENTS.md", "CLAUDE.md"]],
                         ids=["agents", "claude", "both"])
def test_a_guide_file_already_there_is_left_alone_alike_three_ways(workspace, existing):
    mine = {"AGENTS.md": b"# My project\r\nmy own rules\r\n", "CLAUDE.md": b"@docs/mine.md\n"}
    answers = {}
    for route, call in (("sdk", sdk), ("cli", cli), ("mcp", mcp)):
        folder = workspace / f"ws-{route}"
        folder.mkdir()
        for name in existing:
            (folder / name).write_bytes(mine[name])
        answers[route] = call("init", path=folder.name, harness="claude-code")
    assert _same(answers["sdk"], "ws-sdk") == _same(answers["cli"], "ws-cli") == _same(answers["mcp"], "ws-mcp")
    res = answers["sdk"]
    for route in answers:
        for name in existing:
            assert (workspace / f"ws-{route}" / name).read_bytes() == mine[name], (route, name)
    left = {n["file"]: n["why"] for n in res["not_written"]}
    for name in existing:
        assert name not in res["files"], name
    # The skills and the configuration are written all the same.
    assert ".mcp.json" in res["files"] and any(f.endswith("SKILL.md") for f in res["files"])
    if "AGENTS.md" in existing:
        # The guide is not written, and the answer says why. A CLAUDE.md would only import the owner's AGENTS.md:
        # init does not write one either, and says so when there is none.
        assert "never overwrites" in left["AGENTS.md"] and "init an empty folder" in left["AGENTS.md"]
        assert "CLAUDE.md" not in res["files"]
        assert set(left) == ({"AGENTS.md"} if "CLAUDE.md" in existing else {"AGENTS.md", "CLAUDE.md"})
    else:
        # The guide is written; the owner's CLAUDE.md is left, and the answer says how to have it read the guide.
        assert "AGENTS.md" in res["files"]
        assert "never overwrites" in left["CLAUDE.md"] and "@AGENTS.md" in left["CLAUDE.md"]
        assert set(left) == {"CLAUDE.md"}
    # The readable answer says it too.
    from greenware.ops.init import InitResult

    text = InitResult(**res).text()
    assert all(f"not written {name}: " in text for name in left), text


def test_a_failed_guide_write_rolls_back_and_keeps_the_owners_files(workspace, monkeypatch):
    init_module = importlib.import_module("greenware.ops.init")
    root = workspace / "held"
    root.mkdir()
    (root / "CLAUDE.md").write_bytes(b"mine\n")

    def fail_on_guide(file, mode="r", *args, **kwargs):
        if Path(file).name == "AGENTS.md" and "x" in mode:
            raise OSError("simulated write failure")
        return builtins.open(file, mode, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(init_module, "open", fail_on_guide, raising=False)
        result = sdk("init", path=str(root), harness="claude-code")
    assert result["error"]["code"] == "WORKSPACE_WRITE_FAILED"
    assert sorted(p.name for p in root.iterdir()) == ["CLAUDE.md"]
    assert (root / "CLAUDE.md").read_bytes() == b"mine\n"
    retry = sdk("init", path=str(root), harness="claude-code")
    assert "AGENTS.md" in retry["files"] and (root / "CLAUDE.md").read_bytes() == b"mine\n"


@pytest.mark.parametrize("collisions", [
    {"AGENTS.md": "file", "CLAUDE.md": "file"},
    {"AGENTS.md": "directory", "CLAUDE.md": "directory"},
    {"CLAUDE.md": "directory"},
])
def test_recovery_advice_follows_the_kind_of_entry_and_gives_a_working_command(workspace, collisions):
    root = workspace / "held"
    root.mkdir()
    for name, kind in collisions.items():
        entry = root / name
        if kind == "directory":
            entry.mkdir()
        else:
            entry.write_bytes(b"owner instructions\n")
    result = sdk("init", path="held", harness="claude-code")
    advice = " ".join(item["why"] for item in result["not_written"])
    for name, kind in collisions.items():
        entry = root / name
        if kind == "directory":
            assert entry.is_dir() and f"Move or rename the directory named {name}" in advice
        else:
            assert entry.read_bytes() == b"owner instructions\n"
    if "CLAUDE.md" in collisions:
        assert "@AGENTS.md" in advice
    if "AGENTS.md" in collisions:
        command, = re.findall(r"`(greenware init [^`]+)`", advice)
        run = subprocess.run([sys.executable, "-m", *shlex.split(command)], cwd=root,
                             capture_output=True, text=True)
        assert run.returncode == 0, run.stderr
        sample = root / "greenware-guide-example"
        assert (sample / "AGENTS.md").is_file()
        assert (sample / "CLAUDE.md").read_bytes() == b"@AGENTS.md\n"
        assert ".claude/skills/" in (sample / "AGENTS.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("shell", ["Bash", "PowerShell"])
def test_generated_guide_fallback_runs_in_the_named_shell(workspace, shell):
    if shell == "PowerShell":
        pwsh = shutil.which("pwsh")
        if not pwsh:
            pytest.skip("PowerShell is unavailable")
        shell_args = [pwsh, "-NoProfile", "-NonInteractive", "-Command"]
    else:
        git = shutil.which("git")
        bash = Path(git).resolve().parent.parent / "bin" / "bash.exe" if sys.platform == "win32" and git else None
        bash = str(bash) if bash and bash.is_file() else shutil.which("bash")
        if not bash:
            pytest.skip("Bash is unavailable")
        shell_args = [bash, "-c"]
    # Run Python through a link to the installed environment so its packages are still available.
    alias = workspace / "Owner's Python with spaces"
    environment = Path(sys.prefix)
    if sys.platform == "win32":
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(alias), str(environment)],
                       check=True, capture_output=True)
    else:
        alias.symlink_to(environment, target_is_directory=True)
    python = alias / Path(sys.executable).relative_to(environment)
    root = workspace / "fallback"
    initialized = subprocess.run([str(python), "-m", "greenware", "init", "--path", str(root), "--skills"],
                                 cwd=workspace, capture_output=True, text=True)
    assert initialized.returncode == 0, initialized.stderr
    guide = (root / "AGENTS.md").read_text(encoding="utf-8")
    command, = re.findall(rf"{shell}: `([^`]+)`", guide)
    run = subprocess.run([*shell_args, command],
                         cwd=root, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    assert root.as_posix() in run.stdout.replace("\\", "/")


# The capabilities answer.

def test_the_capabilities_answer_names_the_workspace_root_three_ways(workspace, monkeypatch):
    sdk("init", path="ws")
    ws = (workspace / "ws").resolve()
    monkeypatch.chdir(ws)
    caps = three_ways("discover", capabilities=True)["capabilities"]
    assert caps["greenware"] == greenware.__version__
    assert caps["workspace"] == {"root": ws.as_posix(), "folder": ws.as_posix()}
    # From a folder inside the workspace, the root is still the workspace's.
    monkeypatch.chdir(ws / "programs")
    inner = three_ways("discover", capabilities=True)["capabilities"]["workspace"]
    assert inner == {"root": ws.as_posix(), "folder": (ws / "programs").as_posix()}


def test_outside_any_workspace_the_answer_says_so_and_does_not_refuse(workspace):
    caps = three_ways("discover", capabilities=True)["capabilities"]
    assert caps["workspace"]["root"] is None and caps["workspace"]["folder"] == workspace.resolve().as_posix()
    assert "no Greenware workspace" in caps["workspace"]["note"]
    text = greenware.discover(capabilities=True).text()
    assert "workspace  none" in text and "no Greenware workspace" in text


def test_the_server_a_harness_starts_names_its_own_workspace(workspace):
    """The MCP server as the harness's configuration starts it, from another folder: its root is the workspace."""
    sdk("init", path="ws", harness="claude-code")
    ws = (workspace / "ws").resolve()
    server = json.loads((ws / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["greenware"]

    async def ask():
        from fastmcp import Client
        from fastmcp.client.transports import StdioTransport

        transport = StdioTransport(command=server["command"], args=server["args"], env=server["env"] or None,
                                   cwd=str(workspace))
        async with Client(transport) as client:
            res = await client.call_tool("discover", {"capabilities": True})
            return json.loads(res.content[0].text)

    caps = asyncio.run(ask())["capabilities"]
    assert caps["workspace"]["root"] == ws.as_posix() and caps["greenware"] == greenware.__version__
    assert greenware.discover(capabilities=True).capabilities["workspace"]["root"] is None  # the test's own folder


def test_the_skill_checker_holds_each_skill_to_the_workspace_check():
    skills = ROOT / "src" / "greenware" / "guide" / "skills"
    for name in skill_names():
        body = (skills / name / "SKILL.md").read_text(encoding="utf-8")
        assert check_skills.workspace_check_error(body) is None, name
        sections = re.split(r"^(?=## )", body, flags=re.M)
        without = sections[0] + "".join(sections[2:])
        assert "does not start with the workspace check" in check_skills.workspace_check_error(without)
        no_command = body.replace("`greenware discover --capabilities`", "the command line")
        assert "greenware discover --capabilities" in check_skills.workspace_check_error(no_command)


# "(with no shell, stop)" is no longer required word for word.
@pytest.mark.parametrize("instruction", ["tell the user"])
def test_the_skill_checker_requires_a_stop_and_user_notice(instruction):
    skills = ROOT / "src" / "greenware" / "guide" / "skills"
    for name in skill_names():
        body = (skills / name / "SKILL.md").read_text(encoding="utf-8")
        assert check_skills.workspace_check_error(body) is None
        assert check_skills.workspace_check_error(body.replace(instruction, ""))
