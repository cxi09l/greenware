"""Run installed clients with new profiles and a fixed, local-only model endpoint."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .wire import endpoint


def isolated(home):
    # Neither login tokens nor a user's MCP settings belong in the comparison.
    keep = {"SYSTEMROOT", "COMSPEC", "SYSTEMDRIVE", "WINDIR", "PROCESSOR_ARCHITECTURE",
            "NUMBER_OF_PROCESSORS", "PATH", "PATHEXT", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA"}
    env = {k: os.environ[k] for k in keep if k in os.environ}
    locations = {
        "HOME": "", "USERPROFILE": "", "APPDATA": "AppData/Roaming", "LOCALAPPDATA": "AppData/Local",
        "XDG_DATA_HOME": "data", "XDG_CONFIG_HOME": "config", "XDG_STATE_HOME": "state",
        "XDG_CACHE_HOME": "cache", "CODEX_HOME": "codex", "CLAUDE_CONFIG_DIR": "claude",
        "TMP": "tmp", "TEMP": "tmp", "TMPDIR": "tmp",
    }
    for name, place in locations.items():
        (home / place).mkdir(parents=True, exist_ok=True)
        env[name] = str(home / place)
    env.update(PYTHONNOUSERSITE="1", PYTHONUTF8="1", NO_COLOR="1", CI="1",
               NO_PROXY="localhost,127.0.0.1", HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
               DISABLE_TELEMETRY="1", DISABLE_AUTOUPDATER="1", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
               OPENCODE_DISABLE_AUTOUPDATE="1", OPENCODE_DISABLE_MODELS_FETCH="1")
    return env


def _config(trial, env, address):
    ws = trial.workspace
    env["PWD"] = str(ws)
    if trial.client == "codex":
        config = (ws / ".codex/config.toml").read_text(encoding="utf-8")
        # Wait for the live catalog before turn one. Restrict the non-interactive
        # fixture to the requested tools and never change the author's settings.
        config += "required = true\nstartup_timeout_sec = 40\n"
        for name, _ in trial.steps:
            config += f'[mcp_servers.greenware.tools.{name}]\napproval_mode = "approve"\n'
        (Path(env["CODEX_HOME"]) / "config.toml").write_text(
            'model_provider = "fixture"\nmodel = "local"\n[model_providers.fixture]\n'
            f'name = "Local comparison"\nbase_url = "{address}/v1"\nwire_api = "responses"\n' + config,
            encoding="utf-8")
        return ["codex", "exec", "--sandbox", "read-only", "--ephemeral", "--skip-git-repo-check",
                "--json", trial.brief]
    if trial.client == "claude-code":
        env.update(ANTHROPIC_BASE_URL=address, ANTHROPIC_API_KEY="local-placeholder", ENABLE_TOOL_SEARCH="false")
        allowed = ",".join("mcp__greenware__" + name for name, _ in trial.steps)
        return ["claude", "--bare", "--restricted", "--tools", "", "--strict-mcp-config",
                "--mcp-config", ".mcp.json", "--allowedTools", allowed, "--output-format", "json",
                "--no-session-persistence", "-p", trial.brief]
    if trial.client == "opencode":
        data = json.loads((ws / "opencode.json").read_bytes())
        env["GREENWARE_FIXED_ENDPOINT"] = "local-placeholder"
        data["providers"] = {"fixture": {
            "name": "Local comparison", "env": ["GREENWARE_FIXED_ENDPOINT"],
            "package": "@opencode/ai/providers/openai-compatible",
            "settings": {"baseURL": address + "/v1", "encoding": "none"},
            "models": {"local": {"name": "Local comparison"}},
        }}
        data["permissions"] = [dict(action="greenware_" + op, resource="*", effect="allow") for op, _ in trial.steps]
        (ws / "opencode.json").write_text(json.dumps(data), encoding="utf-8")
        return ["opencode", "run", "--standalone", "--model", "fixture/local", "--format", "json", trial.brief]
    raise ValueError(trial.client)


def installed(trial):
    with TemporaryDirectory(prefix="gw-profile-") as home, endpoint(trial) as address:
        env = isolated(Path(home))
        name, *args = _config(trial, env, address)
        command = shutil.which(name + ".cmd") if os.name == "nt" else None
        command = command or shutil.which(name)
        if not command:
            trial.issue = f"{name} is not installed"
            return
        process = subprocess.run([command, *args], cwd=trial.workspace, env=env, stdin=subprocess.DEVNULL,
                                 text=True, errors="replace", capture_output=True, timeout=160)
        if process.returncode:
            trial.issue = f"{name} exited {process.returncode}"
        elif not trial.requests:
            trial.issue = "no tool request reached the local model"
        return process
