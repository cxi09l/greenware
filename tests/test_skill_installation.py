"""M1-07: packaged Agent Skills validation, 5-harness init, MCP resources, and real picture handoff."""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from greenware.guide import list_skills, read_skill
from greenware.ops.init import HARNESSES
from helpers.three_ways import cli, mcp, sdk, three_ways

ROOT = Path(__file__).resolve().parents[1]
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def test_check_skills_script_passes():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_skills.py")],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "OK: 3 Greenware skills validated" in proc.stdout
    assert "Also validated for collections: greenware-remix-asset" in proc.stdout


def _extract_server_cmd(ws: Path, harness: str) -> tuple[str, list[str], dict[str, str] | None]:
    if harness == "claude-code":
        cfg = json.loads((ws / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["greenware"]
        return cfg["command"], cfg["args"], cfg.get("env") or None
    if harness == "antigravity":
        cfg = json.loads((ws / ".agents/mcp_config.json").read_text(encoding="utf-8"))["mcpServers"]["greenware"]
        return cfg["command"], cfg["args"], cfg.get("env") or None
    if harness == "cursor":
        cfg = json.loads((ws / ".cursor" / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]["greenware"]
        return cfg["command"], cfg["args"], cfg.get("env") or None
    if harness == "codex":
        cfg = tomllib.loads((ws / ".codex" / "config.toml").read_text(encoding="utf-8"))["mcp_servers"]["greenware"]
        return cfg["command"], cfg["args"], None
    if harness == "opencode":
        mcp = json.loads((ws / "opencode.json").read_text(encoding="utf-8"))["mcp"]
        assert set(mcp) == {"servers"}
        cfg = mcp["servers"]["greenware"]
        assert cfg["type"] == "local" and cfg.get("disabled", False) is False and "enabled" not in cfg
        assert cfg["protocol"] == "legacy" and cfg["codemode"] is False
        return cfg["command"][0], cfg["command"][1:], None
    if harness == "copilot":
        cfg = json.loads((ws / ".vscode" / "mcp.json").read_text(encoding="utf-8"))["servers"]["greenware"]
        assert cfg["type"] == "stdio"
        return cfg["command"], cfg["args"], None
    raise AssertionError(harness)


def _skill_roots_for(harness: str) -> list[str]:
    roots = [".agents/skills"]
    if harness == "claude-code":
        roots.append(".claude/skills")
    elif harness == "copilot":
        roots.append(".github/skills")
    return roots


@pytest.mark.parametrize("harness", HARNESSES)
def test_every_harness_installs_config_skills_mcp_links_and_picture_handoff(workspace, harness):
    ws_name = f"ws-{harness}"
    res = sdk("init", path=ws_name, harness=harness)
    assert res["harness"] == harness
    ws = workspace / ws_name

    # Verify skill installation, LF-only, and every markdown link resolves on disk.
    skills = list_skills()
    assert len(skills) == 3
    for base in _skill_roots_for(harness):
        for info in skills:
            sdir = ws / base / info.name
            skill_md = sdir / "SKILL.md"
            assert skill_md.is_file(), (harness, skill_md)
            raw = skill_md.read_bytes()
            assert b"\r" not in raw
            for target in LINK_RE.findall(raw.decode("utf-8")):
                if target.startswith(("http://", "https://", "#")):
                    continue
                linked = (sdir / target).resolve()
                assert linked.is_file() and linked.is_relative_to(sdir.resolve()), (harness, info.name, target)

    # Start the generated MCP server config for this harness, read every skill & linked reference over MCP,
    # and perform a real build with PNG picture handoff!
    cmd, args, env = _extract_server_cmd(ws, harness)
    shutil.copyfile(workspace / "programs" / "box.gw.py", ws / "programs" / "box.gw.py")

    async def exercise_mcp():
        from fastmcp import Client
        from fastmcp.client.transports import StdioTransport

        transport = StdioTransport(command=cmd, args=args, env=env)
        async with Client(transport) as client:
            tools = {t.name for t in await client.list_tools()}
            assert {"discover", "build", "check", "measure", "picture", "source", "edit", "matrix"} <= tools

            resources = {str(r.uri) for r in await client.list_resources()}
            assert "greenware://guide/overview" in resources
            overview_res = await client.read_resource("greenware://guide/overview")
            assert "techniques" in json.loads(overview_res[0].text)

            for info in skills:
                uri = f"greenware://skills/{info.name}"
                assert uri in resources
                body = (await client.read_resource(uri))[0].text
                assert body == read_skill(info.name, "SKILL.md")
                # Every relative link in SKILL.md MUST resolve as an MCP resource too!
                for target in LINK_RE.findall(body):
                    if target.startswith(("http://", "https://", "#")):
                        continue
                    ref_uri = f"greenware://skills/{info.name}/{target}"
                    assert ref_uri in resources, (harness, ref_uri)
                    ref_body = (await client.read_resource(ref_uri))[0].text
                    assert ref_body == read_skill(info.name, target)

            built = await client.call_tool("build", {"program": "programs/box.gw.py"})
            payload = json.loads(built.content[0].text)
            images = [item for item in built.content[1:] if getattr(item, "type", None) == "image"]
            return payload, len(images)

    payload, image_count = asyncio.run(exercise_mcp())
    assert payload["asset"] == "box" and payload["bundle"] == "out/box"
    assert image_count >= 2  # sheet.png + values.png handed off over MCP!


def test_init_skills_cli_flags_and_standalone_opt_in(workspace):
    # Standalone --skills without harness writes .agents/skills only.
    standalone = cli("init", path="ws-standalone", skills=True)
    assert ".agents/skills/greenware-author-asset/SKILL.md" in standalone["files"]
    assert not any(f.startswith(".claude/") for f in standalone["files"])

    # Harness with explicit skills=False omits skills cleanly across all three interfaces.
    a = sdk("init", path="ws-optout-sdk", harness="codex", skills=False)
    b = cli("init", path="ws-optout-cli", harness="codex", skills=False)
    c = mcp("init", path="ws-optout-mcp", harness="codex", skills=False)
    assert ".codex/config.toml" in a["files"] and ".codex/config.toml" in b["files"]
    assert not any("SKILL.md" in f for f in a["files"])
    assert not any("SKILL.md" in f for f in b["files"])
    assert ".codex/config.toml" in c["files"] and not any("SKILL.md" in f for f in c["files"])
