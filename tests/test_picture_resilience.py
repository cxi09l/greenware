"""M1-28. Interrupt real isolated draws and read their public answers on all three routes."""
import os
from pathlib import Path

import pytest

import greenware
from greenware.view import worker
from helpers.three_ways import cli, mcp, sdk


# Imported only by the disposable child interpreter. The final successful attempt draws on
# the real selected adapter. No product environment switch can activate these failures.
CHILD_HOOK = r'''
import os
from pathlib import Path
import time

if os.environ.get("GREENWARE_VIEW_IN_PROCESS") == "1":
    from greenware.view import device
    from greenware.errors import GreenwareError

    path = Path(os.environ["GW_TEST_ATTEMPTS"])
    mode = os.environ["GW_TEST_INTERRUPT"]
    original = device.renderer
    if mode == "slow":
        time.sleep(3)

    if mode == "startup_loss":
        constructor = device.Renderer
        def lose_at_open(adapter):
            if path.read_text(encoding="utf8").splitlines()[-1] != "cpu":
                raise device.wgpu.GPUInternalError("Device lost")
            return constructor(adapter)
        device.Renderer = lose_at_open

    def renderer(requested):
        with path.open("a", encoding="utf8") as stream:
            stream.write(requested + "\n")
        calls = path.read_text(encoding="utf8").splitlines()
        gpu = original(requested)
        if mode in ("slow", "startup_loss") or requested == "cpu" or (mode == "crash" and len(calls) > 1):
            return gpu

        def interrupt(*args, **kwargs):
            if mode == "crash":
                os._exit(83)
            if mode == "loss":
                raise device.wgpu.GPUInternalError("Device lost")
            if mode == "hang":
                time.sleep(60)
            raise GreenwareError("BAD_ARGUMENT", "refused test cell", "choose a different view")

        gpu.tile = gpu.view = interrupt
        return gpu

    device.renderer = renderer
'''


@pytest.mark.parametrize("route", [sdk, cli, mcp], ids=("sdk", "cli", "mcp"))
@pytest.mark.parametrize("op", ["picture", "sheet"])
@pytest.mark.parametrize("mode,device,expected", [
    ("crash", "auto", ["auto", "auto"]),
    ("crash", "gpu", ["gpu"]),
    ("loss", "auto", ["auto", "auto", "cpu"]),
    ("startup_loss", "auto", ["auto", "auto", "cpu"]),
    ("hang", "auto", ["auto", "auto", "cpu"]),
    ("refusal", "auto", ["auto"]),
    ("slow", "auto", ["auto"]),
])
def test_worker_failure_policy_on_each_route(workspace, monkeypatch, route, op, mode, device, expected):
    monkeypatch.delenv("GREENWARE_VIEW_IN_PROCESS", raising=False)
    bundle = greenware.build("programs/box.gw.py").bundle
    worker.shutdown_worker()
    hook = workspace / "child_hook"
    hook.mkdir()
    (hook / "sitecustomize.py").write_text(CHILD_HOOK, encoding="utf8")
    attempts = workspace / "attempts.txt"
    monkeypatch.setenv("PYTHONPATH", str(hook) + os.pathsep + os.environ.get("PYTHONPATH", ""))
    monkeypatch.setenv("GW_TEST_ATTEMPTS", str(attempts))
    monkeypatch.setenv("GW_TEST_INTERRUPT", mode)
    monkeypatch.setenv("GREENWARE_VIEW_STARTUP_TIMEOUT_S", "120")
    if mode in ("hang", "slow"):
        monkeypatch.setenv("GREENWARE_VIEW_CELL_TIMEOUT_S", "2.5")
    kw = {"kind": "sides", "size": 96} if op == "picture" else {"sides": ["front", "right"]}
    try:
        result = route(op, bundle=bundle, device=device, **kw)
    finally:
        worker.shutdown_worker()
    assert attempts.read_text(encoding="utf8").splitlines() == expected
    if mode == "refusal":
        assert result["error"]["code"] == "BAD_ARGUMENT"
    elif device == "gpu":
        assert result["error"]["code"] == "VIEW_FAILED"
    else:
        assert "error" not in result, result
        assert all(Path(file).read_bytes().startswith(b"\x89PNG") for file in result["pictures"])
        info = result["device"]
        if mode == "slow":
            assert "recovery_reason" not in info
        elif mode == "crash":
            assert "fresh worker retry" in info["recovery_reason"] and "exit" in info["recovery_reason"]
        else:
            assert info["type"] == "CPU" and "CPU fallback" in info["recovery_reason"]
            assert ("timed out during cell 1" if mode == "hang" else "lost") in info["recovery_reason"]



def test_worker_start_os_refusal_is_actionable_and_not_retried(monkeypatch):
    from greenware.errors import GreenwareError

    worker.shutdown_worker()
    launches = []
    def refuse(*args, **kwargs):
        launches.append(True)
        raise PermissionError("child launch refused")
    monkeypatch.setattr(worker.subprocess, "Popen", refuse)
    with pytest.raises(GreenwareError) as failed:
        worker._draw({"op": "picture", "device": "auto"})
    assert failed.value.code == "VIEW_FAILED" and "start a child process" in failed.value.next
    assert launches == [True] and worker.worker_pid() is None
