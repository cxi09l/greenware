"""Two processes editing one working copy must agree on which revision they changed."""
from __future__ import annotations

import multiprocessing
import os
import stat
from concurrent.futures import ProcessPoolExecutor, wait
from unittest.mock import patch

import pytest

import greenware
from greenware.errors import GreenwareError
from greenware.ops import revisions
from greenware.ops import build as build_module


def _editor(root, base, name, fail_first, ready, resume):
    path = root / "programs" / "box.gw.py"
    original_check, original_build = revisions.matches, build_module.build

    def hold():
        ready.set()
        assert resume.wait(30), "parent did not release the first editor"

    def checked(*args):
        valid = original_check(*args)
        if name == "first" and not fail_first:
            hold()  # after validation, before publishing the working copy
        return valid

    def building(*args, **kwargs):
        if name == "first" and fail_first:
            hold()  # while the working copy contains the edit that will be rolled back
        return original_build(*args, **kwargs)

    width = "0.55" if name == "first" else "0.75"
    edits = [{"old": '"width": 0.4', "new": f'"width": {width}'}]
    if fail_first and name == "first":
        edits.append({"old": "return asset", "new": "raise ValueError('failed before publication')"})
    if name == "second":
        ready.set()
    with patch.object(revisions, "matches", checked), patch.object(build_module, "build", building):
        try:
            result = greenware.edit(str(path), base, edits, out=str(root / name))
        except GreenwareError as error:
            return error.code, None
        return "ok", result.source


@pytest.mark.parametrize("fail_first", [False, True], ids=["commit", "rollback"])
def test_edit_waits_for_the_same_working_copy_across_processes(workspace, fail_first):
    marker = workspace / ".greenware" / "workspace.json"
    marker.parent.mkdir()
    marker.write_text("{}")
    path = workspace / "programs" / "box.gw.py"
    original = path.read_bytes()
    base = greenware.build(str(path)).source
    ctx = multiprocessing.get_context("spawn")
    with ctx.Manager() as manager, ProcessPoolExecutor(2, mp_context=ctx) as pool:
        first_ready, second_ready, resume = (manager.Event() for _ in range(3))
        first = pool.submit(_editor, workspace, base, "first", fail_first, first_ready, resume)
        try:
            assert first_ready.wait(30)
            second = pool.submit(_editor, workspace, base, "second", fail_first, second_ready, resume)
            assert second_ready.wait(30)
            # Give the second process a chance to act on the old or temporarily edited file.
            # A serialized edit waits here until the first one commits or rolls back.
            wait([second], timeout=1)
        finally:
            resume.set()
        a, b = first.result(timeout=30), second.result(timeout=30)
    if fail_first:
        assert a == ("PROGRAM_FAILED", None) and b[0] == "ok", (a, b)
        winner, width = b[1], b"0.75"
    else:
        assert a[0] == "ok" and b == ("PROGRAM_CHANGED", None), (a, b)
        winner, width = a[1], b"0.55"
    assert path.read_bytes() == original.replace(b'"width": 0.4', b'"width": ' + width)
    assert greenware.source(str(path)).source == winner
    assert greenware.build(str(path)).source == winner


def test_edit_preserves_other_working_files_and_program_mode(workspace):
    marker = workspace / ".greenware" / "workspace.json"
    marker.parent.mkdir()
    marker.write_text("{}")
    path = workspace / "programs" / "box.gw.py"
    if os.name != "nt":
        path.chmod(0o750)
    mode = stat.S_IMODE(path.stat().st_mode)
    sibling = path.with_name("." + path.name + ".edit")
    sibling.write_bytes(b"working notes")
    base = greenware.build(str(path)).source
    greenware.edit(str(path), base, [{"old": '"width": 0.4', "new": '"width": 0.8'}])
    assert sibling.read_bytes() == b"working notes"
    assert stat.S_IMODE(path.stat().st_mode) == mode
