"""M0-10: `init` makes a workspace and wires it into Claude Code."""
from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import tomllib
from importlib import metadata
from pathlib import Path, PureWindowsPath

import pytest

from engines.common import ROOT, keep
from helpers.three_ways import cli, mcp, sdk, three_ways

LAYOUT = ["pyproject.toml", "programs/.gitkeep", "out/.gitignore", ".greenware/workspace.json"]


def _same(result: dict, folder: str) -> dict:
    """A result with its folder and name taken out, to compare runs made in different folders."""
    return {k: v for k, v in result.items() if k not in ("workspace", "name")} | {"_": result["workspace"] == folder}


def test_init_makes_a_uv_project_alike_three_ways(workspace):
    a = sdk("init", path="ws-sdk")
    b = cli("init", path="ws-cli")
    c = mcp("init", path="ws-mcp")
    assert _same(a, "ws-sdk") == _same(b, "ws-cli") == _same(c, "ws-mcp")
    assert a["files"] == LAYOUT and a["harness"] is None and a["name"] == "ws-sdk"
    for folder in ("ws-sdk", "ws-cli", "ws-mcp"):
        for f in LAYOUT:
            assert (workspace / folder / f).is_file(), (folder, f)
        assert not (workspace / folder / ".mcp.json").exists()
    project = tomllib.loads((workspace / "ws-sdk" / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["name"] == "ws-sdk"
    assert project["project"]["dependencies"] == ["greenware"]
    # this greenware is a development copy, so the workspace uses it from its folder, never the index
    source = project["tool"]["uv"]["sources"]["greenware"]
    assert Path(source["path"]).is_absolute() == (workspace.anchor.casefold() != ROOT.anchor.casefold())
    assert (workspace / "ws-sdk" / source["path"]).resolve() == ROOT and source["editable"] is True
    assert a["greenware_source"] == source["path"]
    keep("M0-10", {"init.json": a})


def test_uv_accepts_the_project(workspace):
    sdk("init", path="ws")
    uv = shutil.which("uv")
    assert uv, "uv is needed for workspaces"
    proc = subprocess.run([uv, "lock", "--offline"], cwd=workspace / "ws", capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert (workspace / "ws" / "uv.lock").is_file()


def test_moved_workspace_keeps_its_same_drive_source(workspace):
    if workspace.anchor.casefold() != ROOT.anchor.casefold():
        pytest.skip("the test workspace and the checkout must be on the same drive")
    before = workspace / "first"
    moved = workspace / "second"
    user_output = subprocess.run([sys.executable, "-m", "greenware", "init", "--path", str(before)],
                                 cwd=workspace, capture_output=True, text=True, check=True)
    project = tomllib.loads((before / "pyproject.toml").read_text(encoding="utf-8"))
    source = project["tool"]["uv"]["sources"]["greenware"]
    assert not Path(source["path"]).is_absolute()
    assert f"Greenware source (editable): {source['path']}" in user_output.stdout
    before.rename(moved)
    assert (moved / source["path"]).resolve() == ROOT
    uv = shutil.which("uv")
    assert uv, "uv is needed for workspaces"
    lock = subprocess.run([uv, "lock", "--offline"], cwd=moved, capture_output=True, text=True)
    assert lock.returncode == 0, lock.stderr
    registry = tomllib.loads((moved / "uv.lock").read_text(encoding="utf-8"))
    package, = [package for package in registry["package"] if package["name"] == "greenware"]
    assert (moved / package["source"]["editable"]).resolve() == ROOT


def test_init_reports_the_wheel_path_from_install_metadata(workspace, monkeypatch):
    wheel = workspace / "shared %23 release" / "greenware-0.0.0-py3-none-any.whl"
    wheel.parent.mkdir()
    wheel.touch()
    direct_url = json.dumps({"url": wheel.as_uri(), "archive_info": {}})
    original = metadata.distribution

    class WheelDistribution:
        def read_text(self, filename):
            assert filename == "direct_url.json"
            return direct_url

    monkeypatch.setattr(metadata, "distribution",
                        lambda name: WheelDistribution() if name == "greenware" else original(name))
    result = sdk("init", path="consumer")
    root = workspace / "consumer"
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    source = project["tool"]["uv"]["sources"]["greenware"]
    assert source == {"path": "../shared %23 release/greenware-0.0.0-py3-none-any.whl"}
    assert (root / source["path"]).resolve() == wheel
    assert result["greenware_source"] == source["path"]
    assert result["greenware_editable"] is False


def test_source_on_another_windows_drive_stays_absolute():
    from greenware.ops.init import _relative_source

    root = PureWindowsPath("C:/assets/project")
    source = PureWindowsPath("D:/shared sources/greenware")
    assert _relative_source(root, source) == "D:/shared sources/greenware"


def test_claude_code_gets_a_working_server(workspace):
    r = sdk("init", path="ws", harness="claude-code")
    assert r["files"][:5] == LAYOUT + [".mcp.json"] and r["harness"] == "claude-code"
    assert ".claude/skills/greenware-author-asset/SKILL.md" in r["files"]
    assert ".agents/skills/greenware-author-asset/SKILL.md" in r["files"]
    # Explicit opt-out keeps the minimal harness layout without skills.
    opt_out = sdk("init", path="ws-noskills", harness="claude-code", skills=False)
    assert opt_out["files"] == LAYOUT + [".mcp.json"]
    ws = workspace / "ws"
    config = json.loads((ws / ".mcp.json").read_text(encoding="utf-8"))
    server = config["mcpServers"]["greenware"]
    assert server["type"] == "stdio"
    shutil.copyfile(workspace / "programs" / "box.gw.py", ws / "programs" / "box.gw.py")

    async def through_the_config():
        from fastmcp import Client
        from fastmcp.client.transports import StdioTransport

        transport = StdioTransport(command=server["command"], args=server["args"], env=server["env"] or None)
        async with Client(transport) as client:
            names = {t.name for t in await client.list_tools()}
            res = await client.call_tool("build", {"program": "programs/box.gw.py"})
            return names, json.loads(res.content[0].text)

    names, built = asyncio.run(through_the_config())
    assert {"build", "check", "matrix"} <= names and "init" not in names
    assert built["bundle"] == "out/box"
    assert (ws / "out" / "box" / "box.glb").is_file() and (ws / "out" / "box" / "box.gw.json").is_file()
    redacted = json.loads(json.dumps(config).replace(json.dumps(str(ws))[1:-1], "<workspace>")
                          .replace(json.dumps(sys.executable)[1:-1], "<python>"))
    keep("M0-10", {"init-claude-code.json": r, "mcp.redacted.json": redacted,
                   "build-through-the-config.json": built})


def test_the_harness_is_wired_alike_three_ways(workspace):
    a = sdk("init", path="h-sdk", harness="claude-code")
    b = cli("init", path="h-cli", harness="claude-code")
    c = mcp("init", path="h-mcp", harness="claude-code")
    assert _same(a, "h-sdk") == _same(b, "h-cli") == _same(c, "h-mcp")
    for folder in ("h-sdk", "h-cli", "h-mcp"):
        server = json.loads((workspace / folder / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["greenware"]
        assert server["args"][:4] == ["-m", "greenware", "mcp", "--workspace"]
        assert Path(server["args"][4]) == workspace / folder


def test_a_build_in_the_workspace_lands_under_out(workspace):
    sdk("init", path="ws")
    ws = workspace / "ws"
    shutil.copyfile(workspace / "programs" / "box.gw.py", ws / "programs" / "box.gw.py")
    proc = subprocess.run([sys.executable, "-m", "greenware", "build", "--program", "programs/box.gw.py", "--json"],
                          cwd=ws, capture_output=True, text=True, check=True)
    assert json.loads(proc.stdout.splitlines()[-1])["bundle"] == "out/box"
    assert (ws / "out" / "box" / "box.glb").is_file()


def test_init_never_overwrites(workspace):
    sdk("init", path="ws")
    before = {f: (workspace / "ws" / f).read_bytes() for f in LAYOUT}
    r = three_ways("init", path="ws", harness="claude-code")
    assert r["error"]["code"] == "WORKSPACE_EXISTS"
    assert {f: (workspace / "ws" / f).read_bytes() for f in LAYOUT} == before
    assert not (workspace / "ws" / ".mcp.json").exists()
    (workspace / "plain").mkdir()
    (workspace / "plain" / "pyproject.toml").write_text("[project]\nname = 'mine'\n", encoding="utf-8")
    r = three_ways("init", path="plain")
    assert r["error"]["code"] == "WORKSPACE_EXISTS" and "pyproject.toml" in r["error"]["message"]
    assert (workspace / "plain" / "pyproject.toml").read_text(encoding="utf-8") == "[project]\nname = 'mine'\n"


def test_an_unknown_harness_is_refused(workspace):
    r = three_ways("init", path="ws", harness="no-such-harness")
    assert r["error"]["code"] == "UNKNOWN_HARNESS" and "claude-code" in r["error"]["next"]
    assert not (workspace / "ws").exists()
