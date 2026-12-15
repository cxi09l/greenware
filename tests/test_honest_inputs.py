"""M1-57: a program's declared packages are checked before it runs, the MCP server starts quietly, and the skills hold
no wrongly decoded characters."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from helpers.three_ways import cli, mcp, sdk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

PROGRAM = """# /// script
# dependencies = {deps}
# ///
from greenware import Asset, box
open({marker!r}, "w").write("ran")
def build(p):
    a = Asset("prop")
    a.part(box(.2, .2, .2), group="base", material="wood")
    return a
"""


def write_program(tmp_path, deps, marker=None):
    marker = marker or tmp_path / "ran.txt"
    program = tmp_path / "prop.gw.py"
    program.write_text(PROGRAM.format(deps=json.dumps(deps), marker=str(marker)), encoding="utf-8")
    return program, marker


ROUTES = {"sdk": sdk, "cli": cli, "mcp": mcp}


@pytest.mark.parametrize("route", ROUTES)
def test_a_missing_package_is_refused_before_the_program_runs(tmp_path, route):
    program, marker = write_program(tmp_path, ["greenware-not-a-real-package>=1", "Another_Made.Up[extra]"])
    out = tmp_path / "out"
    body = ROUTES[route]("build", program=str(program), out=str(out))
    error = body["error"]
    assert error["code"] == "MISSING_PACKAGE"
    for name in ("greenware-not-a-real-package", "another-made-up"):
        assert name in error["message"]
    # It names the Python that runs Greenware, which a workspace's own `uv add` need not reach.
    step = f'uv pip install --python "{sys.executable}" "greenware-not-a-real-package>=1" "Another_Made.Up[extra]"'
    assert step in error["next"], error
    assert "dependencies" in error["next"]
    assert not marker.exists(), "the program ran"
    assert not out.exists(), "something was written"


@pytest.mark.parametrize("deps", [["numpy"], ["Pillow>=9"], ["pydantic_core"], ["NumPy", "numpy"],
                                  ["greenware-not-a-real-package; sys_platform == 'nowhere'"]])
def test_an_installed_package_in_any_spelling_builds(tmp_path, deps):
    program, marker = write_program(tmp_path, deps)
    body = sdk("build", program=str(program), out=str(tmp_path / "out"))
    assert "error" not in body, body
    assert marker.read_text() == "ran"


def test_a_requirement_for_this_computer_is_checked(tmp_path):
    program, marker = write_program(tmp_path, ["nope-x; python_version >= '3'"])
    error = sdk("build", program=str(program), out=str(tmp_path / "out"))["error"]
    assert error["code"] == "MISSING_PACKAGE" and '"nope-x"`' in error["next"] and not marker.exists()


@pytest.mark.parametrize("asked", [" @ https://example.invalid/nope.whl", " @ https://h/$(calc.exe)", "===`calc.exe`"])
def test_a_package_asked_for_oddly_gives_no_command(tmp_path, asked):
    """Its bare name may be someone else's package, and the rest is the program's own text."""
    program, marker = write_program(tmp_path, [f"nope-x{asked}"])
    error = sdk("build", program=str(program), out=str(tmp_path / "out"))["error"]
    assert error["code"] == "MISSING_PACKAGE" and "uv pip" not in error["next"] and "$(" not in error["next"], error
    assert "once you have read and trust it" in error["next"] and "calc" not in error["next"] and not marker.exists()


@pytest.mark.parametrize("dep", ["https://example.invalid/foo.whl", "git+https://example.invalid/foo", "", "two words"])
def test_a_requirement_with_no_name_is_refused(tmp_path, dep):
    program, marker = write_program(tmp_path, [dep])
    error = sdk("build", program=str(program), out=str(tmp_path / "out"))["error"]
    assert error["code"] == "BAD_RECIPE" and "package name" in error["message"] and not marker.exists()


def test_dependencies_that_are_not_a_list_of_strings_are_the_recipe_refusal(tmp_path):
    for deps in ("numpy", [1], {"numpy": "1"}):
        program, marker = write_program(tmp_path, deps)
        body = sdk("build", program=str(program), out=str(tmp_path / "out"))
        assert body["error"]["code"] == "BAD_RECIPE", body
        assert not marker.exists()


def test_the_server_starts_quietly_over_stdio(tmp_path):
    initialize = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                  "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                             "clientInfo": {"name": "test", "version": "0"}}}
    initialized = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    tools = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
    proc = subprocess.Popen(
        [sys.executable, "-m", "greenware", "mcp", "--workspace", str(tmp_path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    replies = []
    try:
        for message in (initialize, initialized, tools):
            proc.stdin.write(json.dumps(message) + "\n")
            proc.stdin.flush()
            if "id" in message:
                replies.append(json.loads(proc.stdout.readline()))  # every stdout line is protocol
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            proc.kill()
        stderr = proc.stderr.read()
    proc.stdout.close()
    proc.stderr.close()
    assert [r["id"] for r in replies] == [1, 2]
    assert replies[0]["result"]["serverInfo"]["name"] == "greenware"
    assert any(t["name"] == "build" for t in replies[1]["result"]["tools"])
    for word in ("FastMCP", "fastmcp", "╭", "update", "Server name", "https://"):
        assert word not in stderr, stderr[-1500:]


class _Stub:
    shown = "not called"

    def run(self, show_banner=None):
        type(self).shown = show_banner


def _start_server(monkeypatch):
    import fastmcp

    from greenware.ops import cli as cli_module
    from greenware.ops import mcp as mcp_module

    monkeypatch.setattr(mcp_module, "server", lambda *_: _Stub())
    monkeypatch.setattr(fastmcp.settings, "check_for_updates", "stable")
    cli_module.app()(["mcp"], exit_on_error=False, print_error=False)
    return fastmcp.settings


def test_the_update_check_is_off_and_the_banner_is_not_asked_for(monkeypatch):
    monkeypatch.delenv("FASTMCP_CHECK_FOR_UPDATES", raising=False)
    monkeypatch.delenv("FASTMCP_SHOW_SERVER_BANNER", raising=False)
    settings = _start_server(monkeypatch)
    assert settings.check_for_updates == "off"
    assert _Stub.shown is False


def test_a_value_the_owner_set_in_the_environment_wins(monkeypatch):
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "stable")
    monkeypatch.setenv("FASTMCP_SHOW_SERVER_BANNER", "true")
    settings = _start_server(monkeypatch)
    assert settings.check_for_updates == "stable"
    assert _Stub.shown is None


def _skill_files():
    return sorted(p for p in (ROOT / "src/greenware/guide/skills").rglob("*") if p.is_file())


def test_the_packaged_skills_hold_no_wrongly_decoded_characters():
    import check_skills

    files = _skill_files()
    assert files
    for path in files:
        assert check_skills.bad_characters(path.read_bytes()) is None, path


@pytest.mark.parametrize("bad", ["socketâ€™s", "Object â†’ Update", "cafÃ©",
                                 "a Â  b", "mount�s"])
def test_the_skill_checker_refuses_a_wrongly_decoded_character(bad):
    import check_skills

    assert check_skills.bad_characters(f"fine text\n{bad} more\n".encode("utf-8")) is not None
    assert check_skills.bad_characters("an apostrophe ’ and an arrow → are fine\n".encode("utf-8")) is None
    assert check_skills.bad_characters(b"bytes \xff\xfe are not UTF-8") is not None


def test_the_skill_checker_reports_a_planted_character_in_a_copy(tmp_path):
    import shutil

    import check_skills

    copy = tmp_path / "skills"
    shutil.copytree(ROOT / "src/greenware/guide/skills", copy)
    target = copy / "greenware-check-asset" / "references"
    target.mkdir(exist_ok=True)
    (target / "planted.md").write_bytes("an apostrophe â€™ here\n".encode("utf-8"))
    errors = check_skills.check_skills(copy)
    assert any("planted.md" in e and "wrongly decoded" in e for e in errors), errors[:5]
