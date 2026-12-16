"""The Studio shutdown receipt comes from the host, never the editor payload."""
import base64
import hashlib
import re
import subprocess
from pathlib import Path

import pytest

from greenware.ops import roblox_native as native


@pytest.mark.parametrize("first", ["timeout", "breakpoint", "ok"])
def test_verified_editor_exit_waits_and_discard(monkeypatch, tmp_path, first):
    clock = [1.]
    outcomes = []
    killed = []

    class Child:
        def __init__(self, argv, **kwargs):
            self.reason = first if not outcomes else "ok"
            outcomes.append(self.reason)
            self.returncode = None
            script = Path(argv[argv.index("--runScriptFile")+1]).read_text(encoding="utf-8")
            marker = re.search(r"GW_FINISHED [0-9a-f]+", script).group()
            payload = base64.b64encode(self.reason.encode())
            digest = hashlib.sha256(payload).hexdigest().encode()
            Path(argv[argv.index("--outputFile")+1]).write_bytes(
                b"GW_OUT result "+payload+b"\nGW_END result "+digest+b"\n"+marker.encode()+b"\n")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            assert self.returncode is not None

        def poll(self):
            return self.returncode

        def wait(self, timeout=None):
            if self.returncode is not None:
                return self.returncode
            if self.reason == "timeout":
                clock[0] += timeout
                raise subprocess.TimeoutExpired("fake editor", timeout)
            clock[0] += .25
            self.returncode = 0x80000003 if self.reason == "breakpoint" else 0
            return self.returncode

        def kill(self):
            killed.append(self.reason)
            self.returncode = -1

    monkeypatch.setattr("greenware.ops.roblox_studio_path.studio_path", lambda: tmp_path/"fake")
    monkeypatch.setattr(native.subprocess, "Popen", Child)
    monkeypatch.setattr(native.time, "monotonic", lambda: clock[0])
    timing = {}
    if first == "ok":
        result = native._execute("", timing=timing)
    else:
        with pytest.warns(RuntimeWarning, match="Discarding"):
            result = native._execute("", timing=timing)
    assert result == {"result": b"ok"}
    assert outcomes == (["ok"] if first == "ok" else [first, "ok"])
    assert killed == (["timeout"] if first == "timeout" else [])
    assert timing == {"attempts": len(outcomes), "retry_reasons": outcomes[:-1],
                      "exit_wait_seconds": [15. if why == "timeout" else .25 for why in outcomes]}
