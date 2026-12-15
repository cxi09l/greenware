"""Workspace names and errors describe the paths init can actually use or recover."""
import builtins
from contextlib import ExitStack
import errno
import importlib
import os
from pathlib import Path
import tomllib

import pytest

from helpers.three_ways import sdk

init_module = importlib.import_module("greenware.ops.init")


@pytest.mark.parametrize(("folder", "expected"), [
    ("a" * 70, "a" * 64),
    ("a" * 61 + "_--long-tail", "a" * 61),
])
def test_only_an_inferred_name_is_shortened(tmp_path, folder, expected):
    target = tmp_path / folder
    explicit = sdk("init", path=str(target), name=folder)
    assert explicit["error"]["code"] == "BAD_NAME" and not target.exists()
    inferred = sdk("init", path=str(target))
    assert inferred.get("name") == expected, inferred
    project = tomllib.loads((target / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["name"] == expected


def test_locked_rollback_names_leftovers_and_preserves_replacement(tmp_path, monkeypatch):
    root = tmp_path / "held"
    locked = [root / "pyproject.toml", root / "programs/.gitkeep"]
    rival = root / "out/.gitignore"
    with ExitStack() as handles, monkeypatch.context() as patch:
        def fail_on_config(path, mode, **kwargs):
            if Path(path).name == ".mcp.json":
                replacement = root / "artist.tmp"
                replacement.write_bytes(b"kept by another tool")
                replacement.replace(rival)
                if os.name == "nt":
                    for file in locked:
                        handles.enter_context(builtins.open(file, "rb"))
                raise OSError(errno.ENOSPC, "out of space")
            return builtins.open(path, mode, **kwargs)

        patch.setattr(init_module, "open", fail_on_config, raising=False)
        if os.name != "nt":
            # POSIX permits unlink of an open file. Reproduce Windows' denial on those same files.
            unlink = Path.unlink

            def deny_unlink(path, *args, **kwargs):
                if path in locked:
                    raise PermissionError(errno.EACCES, "file in use", str(path))
                return unlink(path, *args, **kwargs)

            patch.setattr(Path, "unlink", deny_unlink)
        error = sdk("init", path=str(root), harness="claude-code")["error"]

    assert error["code"] == "WORKSPACE_WRITE_FAILED"
    assert all(file.relative_to(root).as_posix() in error["message"] for file in locked), error
    assert ".gitignore" not in error["message"] and "retry" in error["next"]
    assert not (root / ".greenware").exists()
    previous = {file: file.read_bytes() for file in locked}
    assert sdk("init", path=str(root))["error"]["code"] == "WORKSPACE_EXISTS"
    assert {file: file.read_bytes() for file in locked} == previous
    assert rival.read_bytes() == b"kept by another tool"


@pytest.mark.parametrize("rival_directory", [True, False], ids=["late-directory", "access-denied"])
def test_exclusive_open_distinguishes_directory_from_access_denial(tmp_path, monkeypatch, rival_directory):
    root = tmp_path / "workspace"
    target = root / ".mcp.json"

    def open_config(path, mode, **kwargs):
        if Path(path) == target:
            if rival_directory:
                target.mkdir()
                (target / "note.txt").write_bytes(b"other owner")
                return builtins.open(path, mode, **kwargs)
            raise PermissionError(errno.EACCES, "access denied", str(path))
        return builtins.open(path, mode, **kwargs)

    monkeypatch.setattr(init_module, "open", open_config, raising=False)
    error = sdk("init", path=str(root), harness="claude-code")["error"]
    if rival_directory:
        assert error["code"] == "WORKSPACE_EXISTS" and ".mcp.json" in error["message"], error
        assert list(root.iterdir()) == [target]
        assert (target / "note.txt").read_bytes() == b"other owner"
    else:
        assert error["code"] == "WORKSPACE_WRITE_FAILED" and not root.exists()
