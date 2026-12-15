"""M1-56: a lock keeps other processes out, and leaves no file behind."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from greenware.bundle import storage
from greenware.bundle.storage import path_lock
from greenware.errors import GreenwareError
from helpers.three_ways import sdk

CHILD = """
import sys, time
from pathlib import Path
from greenware.bundle.storage import path_lock

target, log, rounds = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
for _ in range(rounds):
    with path_lock(target, "bundle"):
        busy = log.with_suffix(".busy")
        busy.touch(exist_ok=False)   # raises if any other holder is inside
        n = int(log.read_text())
        time.sleep(0.002)
        log.write_text(str(n + 1))
        busy.unlink()
"""


@pytest.fixture
def home(tmp_path, monkeypatch):
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    monkeypatch.chdir(tmp_path)
    return folder


def _files(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def test_many_processes_take_turns_and_leave_nothing(home, tmp_path):
    log = tmp_path / "count.txt"
    log.write_text("0")
    workers = [subprocess.Popen([sys.executable, "-c", CHILD, str(tmp_path / "out/x"), str(log), "25"],
                                stderr=subprocess.PIPE, text=True) for _ in range(6)]
    for w in workers:
        _, err = w.communicate(timeout=120)
        assert w.returncode == 0, err
    assert log.read_text() == "150"
    assert _files(home) == []


def test_threads_of_one_process_take_turns(home, tmp_path):
    inside, most = [], []

    def work():
        for _ in range(40):
            with path_lock(tmp_path / "x", "bundle"):
                inside.append(1)
                most.append(len(inside))
                time.sleep(0.0005)
                inside.pop()

    threads = [threading.Thread(target=work) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert max(most) == 1 and len(most) == 480 and _files(home) == []


def test_a_holder_that_is_killed_lets_go(home, tmp_path):
    held = subprocess.Popen([sys.executable, "-c", "import sys, time\nfrom pathlib import Path\n"
                             "from greenware.bundle.storage import path_lock\n"
                             "with path_lock(Path(sys.argv[1]), 'bundle'):\n    print('in', flush=True)\n"
                             "    time.sleep(60)\n", str(tmp_path / "x")], stdout=subprocess.PIPE, text=True)
    assert held.stdout.readline().strip() == "in"
    held.kill()
    held.wait()
    with path_lock(tmp_path / "x", "bundle"):
        pass
    assert _files(home) == []


def test_a_lock_that_stays_held_is_refused_with_a_step(home, tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "LOCK_WAIT_S", 0.2)
    with path_lock(tmp_path / "x", "bundle"):
        with pytest.raises(GreenwareError) as refused:
            with path_lock(tmp_path / "x", "bundle"):
                raise AssertionError("two holders")
        assert refused.value.code == "BUNDLE_LOCK_FAILED" and "retry" in refused.value.next


def test_a_workspaces_locks_live_in_the_workspace(home, tmp_path, monkeypatch):
    assert "error" not in sdk("init", path="ws")
    monkeypatch.chdir(tmp_path / "ws")
    with path_lock(Path("out/box"), "bundle"):
        assert [p.split("/")[:2] for p in _files(Path(".greenware/locks"))] == [["bundle", p.split("/")[1]]
                                                                                for p in _files(Path(".greenware/locks"))]
        assert _files(Path(".greenware/locks")) and _files(home) == []
    assert _files(Path(".greenware/locks")) == []


def test_a_workspace_that_cannot_be_written_falls_back_to_the_home_folder(home, tmp_path, monkeypatch):
    assert "error" not in sdk("init", path="ws")
    (tmp_path / "ws/.greenware/locks").write_text("not a folder")
    with path_lock(tmp_path / "ws/out/box", "bundle"):
        assert len(_files(home)) == 1
    assert _files(home) == []


def test_a_whole_session_leaves_no_lock_file(home, tmp_path, monkeypatch):
    assert "error" not in sdk("init", path="ws")
    for folder in (tmp_path / "ws", tmp_path / "plain"):
        folder.mkdir(exist_ok=True)
        monkeypatch.chdir(folder)
        built = sdk("build", program="programs/a.gw.py", text="from greenware import Asset, box\n\ndef build(p):\n"
                    "    a = Asset('a')\n    a.part(box(1, 1, 1), group='g', material='wood')\n    return a\n")
        for op, given in (("check", {}), ("measure", {}), ("picture", {"kind": "orbit"}), ("sheet", {})):
            assert "error" not in sdk(op, bundle=built["bundle"], **given), op
        assert "error" not in sdk("importers", out="importers")
        assert [f for f in _files(folder) if f.endswith((".lock", ".db"))] == []
    assert [f for f in _files(home) if "lock" in f] == []


def test_a_ctrl_c_while_waiting_closes_the_open_file_and_leaves_no_lock_file(home, tmp_path, monkeypatch):
    opened = []
    real = storage._open
    monkeypatch.setattr(storage, "_open", lambda path: opened.append(real(path)) or opened[-1])

    def interrupt(_seconds):
        raise KeyboardInterrupt

    with path_lock(tmp_path / "x", "bundle"):
        with monkeypatch.context() as scoped:
            scoped.setattr(storage.time, "sleep", interrupt)
            with pytest.raises(KeyboardInterrupt):
                with path_lock(tmp_path / "x", "bundle"):
                    raise AssertionError("two holders")
        waiter, = opened[1:]
        with pytest.raises(OSError):  # the waiter's file was closed (a closed number names nothing)
            os.fstat(waiter)
    assert _files(home) == []
