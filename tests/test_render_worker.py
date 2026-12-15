"""M1-09: out-of-process WebGPU worker isolation, crash reporting, and automatic recovery."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import greenware
from greenware.errors import GreenwareError
from greenware.view import worker


def test_parent_process_never_imports_wgpu_during_build_and_sheet(workspace):
    """Running build() and sheet() via the default worker keeps wgpu out of the caller's address space."""
    script = (
        "import json, sys\n"
        "from greenware import build, sheet\n"
        "b = build('programs/box.gw.py')\n"
        "s = sheet(b.bundle, sides=['front'])\n"
        "print(json.dumps({'wgpu_loaded': 'wgpu' in sys.modules, 'pictures': len(b.pictures), 'tiles': len(s.tiles)}))\n"
    )
    env = {k: v for k, v in os.environ.items() if k != "GREENWARE_VIEW_IN_PROCESS"}
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=workspace, capture_output=True, text=True, env=env, check=True,
    )
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    assert data["wgpu_loaded"] is False
    assert data["pictures"] == 2 and data["tiles"] >= 2


def test_worker_crash_reports_view_failed_and_recovers_on_retry(workspace, monkeypatch):
    """If the render worker crashes abruptly mid-request, the caller stays alive, receives VIEW_FAILED,
    and the next draw spawns a fresh worker and returns identical PNG bytes."""
    monkeypatch.delenv("GREENWARE_VIEW_IN_PROCESS", raising=False)
    worker.shutdown_worker()
    built = greenware.build("programs/box.gw.py")
    first_pid = worker.worker_pid()
    assert first_pid is not None and first_pid != os.getpid()
    baseline_png = Path(built.pictures[0]).read_bytes()

    # Simulate an abrupt mid-draw native crash by killing the worker right as call() sends a request.
    live_worker = worker._WORKER
    assert live_worker is not None
    orig_call = live_worker.call

    def crash_mid_draw(request, *, timeout_s):
        live_worker._proc.kill()
        live_worker._proc.wait(timeout=5.0)
        return orig_call(request, timeout_s=timeout_s)

    monkeypatch.setattr(live_worker, "call", crash_mid_draw)
    with pytest.raises(GreenwareError) as exc_info:
        greenware.sheet(built.bundle, device="gpu")
    assert exc_info.value.code == "VIEW_FAILED"
    assert worker.worker_pid() is None

    # Immediate retry automatically starts a new worker with a fresh PID and produces identical sheets!
    recovered = greenware.sheet(built.bundle, device="gpu")
    second_pid = worker.worker_pid()
    assert second_pid is not None and second_pid != first_pid
    assert Path(recovered.pictures[0]).read_bytes() == baseline_png


def test_hung_worker_times_out_cleanly_and_recovers(workspace, monkeypatch):
    """A hung render worker is killed at timeout, reports VIEW_FAILED, and recovers on the next call."""
    monkeypatch.delenv("GREENWARE_VIEW_IN_PROCESS", raising=False)
    worker.shutdown_worker()
    built = greenware.build("programs/box.gw.py")
    first_pid = worker.worker_pid()
    assert first_pid is not None

    # Replace _read_frame inside worker to simulate a silent stall past GREENWARE_VIEW_TIMEOUT_S.
    monkeypatch.setenv("GREENWARE_VIEW_TIMEOUT_S", "0.25")
    orig_read_frame = worker._read_frame

    def stalled_read(stream):
        time.sleep(1.5)
        return None

    monkeypatch.setattr(worker, "_read_frame", stalled_read)
    with pytest.raises(GreenwareError) as exc_info:
        greenware.sheet(built.bundle)
    assert exc_info.value.code == "VIEW_FAILED" and "timed out" in exc_info.value.message
    assert worker.worker_pid() is None

    monkeypatch.setattr(worker, "_read_frame", orig_read_frame)
    monkeypatch.delenv("GREENWARE_VIEW_TIMEOUT_S", raising=False)
    recovered = greenware.sheet(built.bundle, sides=["front"])
    assert len(recovered.pictures) == 2
    assert worker.worker_pid() not in (None, first_pid)


# The same failures through the CLI and MCP (second review, N3). Retry and a CPU fall-back for drawing are M1-28's;
# here each route must report the worker's failure as VIEW_FAILED, in its own form, and the next call must draw.

def _cli(workspace, env, *args):
    from helpers.three_ways import cli_args

    proc = subprocess.run(cli_args(*args[:1], **args[1]), capture_output=True, text=True, cwd=workspace, env=env,
                          timeout=600)
    body = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else None
    return proc, body


@pytest.mark.parametrize("op", ["build", "sheet"])
def test_cli_reports_a_hung_worker_and_the_next_call_draws(workspace, op):
    """A worker that does not answer within GREENWARE_VIEW_TIMEOUT_S is killed; the CLI says VIEW_FAILED as JSON
    with exit code 2 (a reported failure), never a traceback, and the next CLI call draws."""
    base = {k: v for k, v in os.environ.items() if k not in ("GREENWARE_VIEW_IN_PROCESS", "GREENWARE_VIEW_TIMEOUT_S")}
    built = greenware.build("programs/box.gw.py")
    kw = {"program": "programs/box.gw.py"} if op == "build" else {"bundle": built.bundle, "sides": ["front"]}
    proc, body = _cli(workspace, {**base, "GREENWARE_VIEW_TIMEOUT_S": "0.001"}, op, kw)
    assert proc.returncode == 2, (proc.returncode, proc.stdout[-2000:], proc.stderr[-2000:])
    assert "Traceback" not in proc.stderr, proc.stderr[-2000:]
    assert body["error"]["code"] == "VIEW_FAILED" and "timed out" in body["error"]["message"], body
    assert "retry" in body["error"]["next"], body
    proc, body = _cli(workspace, base, op, kw)
    assert proc.returncode == 0 and "error" not in body, (proc.stdout[-2000:], proc.stderr[-2000:])
    assert body["pictures"] and all(Path(p).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" for p in body["pictures"])


def test_mcp_reports_a_crashed_worker_and_the_next_call_draws(workspace, monkeypatch):
    """The SDK test's crash, through MCP: the tool answers VIEW_FAILED with isError set, and the next call starts a
    fresh worker and draws the same picture."""
    from helpers.three_ways import mcp_with_images

    monkeypatch.delenv("GREENWARE_VIEW_IN_PROCESS", raising=False)
    worker.shutdown_worker()
    built = greenware.build("programs/box.gw.py")
    first_pid = worker.worker_pid()
    assert first_pid is not None
    baseline = Path(built.pictures[0]).read_bytes()
    live_worker = worker._WORKER
    orig_call = live_worker.call

    def crash_mid_draw(request, *, timeout_s):
        live_worker._proc.kill()
        live_worker._proc.wait(timeout=5.0)
        return orig_call(request, timeout_s=timeout_s)

    monkeypatch.setattr(live_worker, "call", crash_mid_draw)
    body, images = mcp_with_images("sheet", bundle=built.bundle, device="gpu")  # the helper checks isError matches the body
    assert body["error"]["code"] == "VIEW_FAILED" and not images, body
    assert "retry" in body["error"]["next"] and worker.worker_pid() is None
    body, images = mcp_with_images("sheet", bundle=built.bundle, device="gpu")
    assert "error" not in body and images, body
    assert worker.worker_pid() not in (None, first_pid)
    assert Path(body["pictures"][0]).read_bytes() == baseline


def test_mcp_reports_a_hung_worker_and_the_next_call_draws(workspace, monkeypatch):
    from helpers.three_ways import mcp_with_images

    monkeypatch.delenv("GREENWARE_VIEW_IN_PROCESS", raising=False)
    worker.shutdown_worker()
    built = greenware.build("programs/box.gw.py")
    first_pid = worker.worker_pid()
    monkeypatch.setenv("GREENWARE_VIEW_TIMEOUT_S", "0.25")
    orig_read_frame = worker._read_frame

    def stalled_read(stream):
        time.sleep(1.5)
        return None

    monkeypatch.setattr(worker, "_read_frame", stalled_read)
    body, images = mcp_with_images("sheet", bundle=built.bundle)
    assert body["error"]["code"] == "VIEW_FAILED" and "timed out" in body["error"]["message"] and not images, body
    assert worker.worker_pid() is None
    monkeypatch.setattr(worker, "_read_frame", orig_read_frame)
    monkeypatch.delenv("GREENWARE_VIEW_TIMEOUT_S", raising=False)
    body, images = mcp_with_images("sheet", bundle=built.bundle, sides=["front"])
    assert "error" not in body and len(images) == 2, body
    assert worker.worker_pid() not in (None, first_pid)
