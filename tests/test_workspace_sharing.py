"""Workflow regressions seen while several fresh authors used the Windows queue."""
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

from greenware.bundle import storage
from greenware.bundle.ids import source_id
from greenware.errors import GreenwareError
from greenware.ops import revisions


def _case(tmp_path):
    (tmp_path / ".greenware").mkdir()
    (tmp_path / revisions.MARKER).write_text("{}")
    source = "def build(p): return p\n"
    program = tmp_path / "stand.gw.py"
    program.write_text(source)
    return program, source, {"source": source_id(source, {}), "params": {}}, {}


def _denied(number):
    error = PermissionError("brief conflict")
    error.winerror = number
    return error


@pytest.mark.parametrize("number", [5, 32, 33])
def test_retry_keeps_one_immutable_revision(tmp_path, monkeypatch, number):
    case = _case(tmp_path)
    rename, utime = os.rename, os.utime
    waits = []
    monkeypatch.setattr(storage.time, "sleep", waits.append)

    def delayed(callback):
        attempted = False

        def write(*args, **kwargs):
            nonlocal attempted
            if not attempted:
                attempted = True
                raise _denied(number)
            callback(*args, **kwargs)
        return write

    monkeypatch.setattr(os, "rename", delayed(rename))
    folder = revisions.store(*case)
    meta = folder / "revision.json"
    before = (meta.read_bytes(), meta.stat().st_mtime_ns)
    monkeypatch.setattr(os, "utime", delayed(utime))
    assert folder == revisions.store(*case)
    assert waits == [.02, .02] and list(folder.parent.iterdir()) == [folder]
    assert before == (meta.read_bytes(), meta.stat().st_mtime_ns)
    assert revisions.load(case[0], case[2]["source"]).text == case[1]


@pytest.mark.parametrize("number, tries", [(5, 6), (19, 1)])
def test_permanent_refusal_does_not_publish(tmp_path, monkeypatch, number, tries):
    case = _case(tmp_path)
    calls = []

    def denied(*args):
        calls.append(args)
        raise _denied(number)

    monkeypatch.setattr(os, "rename", denied)
    monkeypatch.setattr(storage.time, "sleep", lambda _: None)
    with pytest.raises(GreenwareError) as result:
        revisions.store(*case)
    assert result.value.code == "REVISION_NOT_KEPT" and len(calls) == tries
    assert not list(revisions.revisions_dir(case[0]).iterdir())
    assert case[0].read_text() == case[1]


def test_wait_does_not_prefix_a_json_response(tmp_path, monkeypatch, capfd):
    path = Path(__file__).resolve().parents[1] / "scripts" / "one_at_a_time.py"
    spec = importlib.util.spec_from_file_location("queue_for_json", path)
    queue = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(queue)
    held = tmp_path / "drawing.lock"
    held.mkdir()
    monkeypatch.setattr(queue, "take", lambda lock: (held, 6.0))
    monkeypatch.setattr(queue, "keep_fresh", lambda folder: None)
    assert queue.main([sys.executable, "-c", "import json; print(json.dumps(dict(ok=True)))"]) == 0
    out, err = capfd.readouterr()
    assert json.loads(out) == {"ok": True} and "waited 6 s" in err
    assert not held.exists()
