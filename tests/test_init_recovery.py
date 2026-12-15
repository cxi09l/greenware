"""Failed initializations preserve user data and leave the workspace usable for retry."""
import builtins
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import threading

import pytest

from helpers.three_ways import cli, cli_args, sdk, three_ways


def test_parent_file_conflict_is_reported_before_creating_project_files(workspace):
    root = workspace / "Asset Workspace"
    root.mkdir()
    obstruction = root / "out"
    observation = b"artist notes\r\n"
    obstruction.write_bytes(observation)

    result = three_ways("init", path=root.name, harness="claude-code")
    assert result["error"]["code"] == "WORKSPACE_EXISTS"
    assert "out" in result["error"]["message"]
    assert list(root.iterdir()) == [obstruction]
    assert obstruction.read_bytes() == observation
    obstruction.rename(root / "notes.txt")
    retry = cli("init", path=root.name, harness="claude-code")
    assert ".mcp.json" in retry["files"] and (root / "notes.txt").read_bytes() == observation


@pytest.mark.parametrize("existing_root", [False, True])
def test_failed_last_write_restores_owned_paths_and_allows_retry(workspace, monkeypatch, existing_root):
    import importlib

    init_module = importlib.import_module("greenware.ops.init")
    root = workspace / "nested" / "project"
    if existing_root:
        (root / "out").mkdir(parents=True)
        (root / "programs").mkdir()
        (root / "programs" / "user.gw.py").write_bytes(b"# prior user program\n")

    class FailedWrite:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def fileno(self):
            return self.stream.fileno()

        def write(self, content):
            self.stream.write(content[:4])  # The last file really was created and partially written.
            if existing_root:
                (root / "out" / "other.txt").write_bytes(b"arrived during init")
            raise OSError("simulated write failure")

    def fail_on_config(file, mode="r", *args, **kwargs):
        stream = builtins.open(file, mode, *args, **kwargs)
        return FailedWrite(stream) if Path(file).name == ".mcp.json" and "x" in mode else stream

    with monkeypatch.context() as patch:
        patch.setattr(init_module, "open", fail_on_config, raising=False)
        result = sdk("init", path=str(root), harness="claude-code")
    assert result["error"]["code"] == "WORKSPACE_WRITE_FAILED"
    if existing_root:
        assert sorted(p.relative_to(root).as_posix() for p in root.rglob("*")) == [
            "out", "out/other.txt", "programs", "programs/user.gw.py"]
        assert (root / "out/other.txt").read_bytes() == b"arrived during init"
        assert (root / "programs/user.gw.py").read_bytes() == b"# prior user program\n"
    else:
        assert not root.parent.exists()
    retry = cli("init", path=str(root), harness="claude-code")
    assert all((root / path).is_file() for path in retry["files"])


def test_two_cli_initializers_leave_one_complete_workspace(workspace):
    root = workspace / "shared"
    start = threading.Barrier(2)

    def run(name):
        start.wait(timeout=30)
        proc = subprocess.run(cli_args("init", path=str(root), name=name, harness="claude-code"),
                              capture_output=True, text=True, timeout=90)
        return proc.returncode, json.loads(proc.stdout)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(run, ["left", "right"]), key=lambda row: row[0])
    (winner_status, winner), (loser_status, loser) = results
    assert (winner_status, loser_status) == (0, 2)
    assert loser["error"]["code"] == "WORKSPACE_EXISTS"
    assert all((root / path).is_file() for path in winner["files"])
    descriptor = json.loads((root / ".greenware/workspace.json").read_bytes())
    assert descriptor["name"] == winner["name"]
    assert f'name = "{winner["name"]}"' in (root / "pyproject.toml").read_text(encoding="utf-8")
