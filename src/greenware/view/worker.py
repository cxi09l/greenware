"""Isolated child-process WebGPU worker for look-1 review sheets.

Keeping `wgpu` inside a persistent child worker keeps graphics drivers out of the caller/MCP server
address space. A worker reports when each cell begins. Auto draws can restart on a fresh device.
"""
from __future__ import annotations

import atexit
import os
import math
import pickle
import queue
import struct
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

from greenware.errors import GreenwareError

DEFAULT_TIMEOUT_S = 120.0
_LOCK = threading.RLock()
_WORKER: "_RenderWorker | None" = None


def _write_frame(stream, payload: bytes) -> None:
    stream.write(struct.pack("<I", len(payload)))
    stream.write(payload)
    stream.flush()


def _read_exact(stream, count: int) -> bytes | None:
    chunks = bytearray()
    while len(chunks) < count:
        chunk = stream.read(count - len(chunks))
        if not chunk:
            return None
        chunks.extend(chunk)
    return bytes(chunks)


def _read_frame(stream) -> bytes | None:
    header = _read_exact(stream, 4)
    if header is None:
        return None
    (length,) = struct.unpack("<I", header)
    return _read_exact(stream, length)


class _RenderWorker:
    def __init__(self) -> None:
        self._stderr = tempfile.TemporaryFile(prefix="gw-view-worker-")
        env = {
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "GREENWARE_VIEW_IN_PROCESS": "1",
        }
        try:
            self._proc = subprocess.Popen(
                [sys.executable, "-m", "greenware.view.worker"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self._stderr,
                env=env,
            )
        except OSError as exc:
            self._stderr.close()
            raise GreenwareError("VIEW_FAILED", "the WebGPU worker process could not start",
                                 "check that Python can start a child process and retry the draw") from exc

    @property
    def pid(self) -> int:
        return self._proc.pid

    def alive(self) -> bool:
        return self._proc.poll() is None

    def _stderr_tail(self) -> str:
        try:
            self._stderr.flush()
            size = self._stderr.seek(0, os.SEEK_END)
            self._stderr.seek(max(size - 1024, 0))
            data = self._stderr.read(1024)
            return data.decode("utf-8", errors="replace").strip()
        except OSError:
            return ""

    def close(self) -> None:
        proc = self._proc
        for pipe in (proc.stdin, proc.stdout):
            if pipe is not None:
                try:
                    pipe.close()
                except OSError:
                    pass
        if proc.poll() is None:
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    pass
        try:
            self._stderr.close()
        except OSError:
            pass

    def call(self, request: dict[str, Any], *, timeout_s: float) -> dict[str, Any]:
        if not self.alive() or self._proc.stdin is None or self._proc.stdout is None:
            raise EOFError("worker is not running")
        payload = pickle.dumps(request, protocol=pickle.HIGHEST_PROTOCOL)
        events = queue.Queue()

        def exchange():
            try:
                _write_frame(self._proc.stdin, payload)
                while True:
                    raw = _read_frame(self._proc.stdout)
                    if raw is None:
                        events.put(("eof", None))
                        return
                    message = pickle.loads(raw)
                    if "cell" not in message:
                        events.put(("result", message))
                        return
                    events.put(("cell", message["cell"]))
            except Exception as exc:
                events.put(("error", exc))

        thread = threading.Thread(target=exchange, daemon=True)
        thread.start()
        phase = "start-up"
        budget = _timeout("GREENWARE_VIEW_STARTUP_TIMEOUT_S")
        while True:
            try:
                kind, value = events.get(timeout=budget)
            except queue.Empty:
                self._proc.kill()
                self._proc.wait(timeout=5)
                thread.join(timeout=1.0)
                raise TimeoutError(f"WebGPU review worker timed out during {phase} after {budget:g} s") from None
            if kind == "result":
                return value
            if kind == "error":
                raise value
            if kind == "cell":
                phase, budget = f"cell {value}", timeout_s
                continue
            break
        if kind == "eof":
            code = self._proc.poll()
            if code is None:
                try:
                    code = self._proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    code = None
            tail = self._stderr_tail()
            detail = f" (exit {code})" if code is not None else ""
            if tail:
                detail += f": {tail.splitlines()[-1]}"
            raise EOFError(f"WebGPU review worker stopped unexpectedly{detail}")
        raise EOFError("worker returned an unknown response")


def _get_worker() -> _RenderWorker:
    global _WORKER
    if _WORKER is None or not _WORKER.alive():
        if _WORKER is not None:
            _WORKER.close()
        _WORKER = _RenderWorker()
    return _WORKER


def shutdown_worker() -> None:
    """Stop the background WebGPU worker cleanly (called at process exit or in tests)."""
    global _WORKER
    with _LOCK:
        if _WORKER is not None:
            _WORKER.close()
            _WORKER = None


atexit.register(shutdown_worker)


def worker_pid() -> int | None:
    """Return the active render worker PID if running, else None."""
    with _LOCK:
        if _WORKER is not None and _WORKER.alive():
            return _WORKER.pid
        return None


def _timeout(key="GREENWARE_VIEW_CELL_TIMEOUT_S") -> float:
    raw = os.environ.get(key) or os.environ.get("GREENWARE_VIEW_TIMEOUT_S")
    if not raw:
        return DEFAULT_TIMEOUT_S
    try:
        val = float(raw)
        return val if math.isfinite(val) and 0 < val < threading.TIMEOUT_MAX else DEFAULT_TIMEOUT_S
    except ValueError:
        return DEFAULT_TIMEOUT_S


class _Interrupted(GreenwareError):
    """A stopped, unresponsive or lost device. Only this failure permits automatic replay."""


def _rpc(request: dict[str, Any]) -> dict[str, Any]:
    global _WORKER
    timeout_s = _timeout()
    with _LOCK:
        worker = _get_worker()
        try:
            resp = worker.call(request, timeout_s=timeout_s)
        except TimeoutError as exc:
            worker.close()
            _WORKER = None
            raise _Interrupted(
                "VIEW_FAILED",
                str(exc),
                "check the graphics driver and retry the draw; a fresh worker will start automatically",
            ) from None
        except (EOFError, OSError, pickle.UnpicklingError) as exc:
            worker.close()
            _WORKER = None
            raise _Interrupted(
                "VIEW_FAILED",
                str(exc) if str(exc) else "WebGPU review worker stopped unexpectedly",
                "retry the draw; a fresh worker will start automatically",
            ) from None
        if not resp.get("ok"):
            err = resp.get("error") or {}
            failure = GreenwareError
            if resp.get("device_lost"):
                worker.close()
                _WORKER = None
                failure = _Interrupted
            raise failure(
                err.get("code", "VIEW_FAILED"),
                err.get("message", "WebGPU could not finish the review sheets"),
                err.get("next") or "check the graphics driver and retry the draw",
            )
        return resp


def _draw(request):
    """Retry only interrupted auto draws. Publish a single complete attempt and its actual device."""
    requested = request["device"]
    devices = ("auto", "auto", "cpu") if requested == "auto" else (requested,)
    failures = []
    with _LOCK:
        for attempt, device in enumerate(devices, start=1):
            try:
                result = _rpc({**request, "device": device})["result"]
            except _Interrupted as exc:
                failures.append(exc.message)
                if attempt == len(devices):
                    if len(failures) == 1:
                        raise
                    raise GreenwareError("VIEW_FAILED", "draw attempts failed: " + " | ".join(failures),
                                         "check the graphics driver and retry the draw") from None
                continue
            if failures:
                action = "CPU fallback" if device == "cpu" else "fresh worker retry"
                reason = action + " after " + " | ".join(failures)
                if request["op"] == "picture":
                    for view in result["views"]:
                        view["device"] = {**view["device"], "recovery_reason": reason}
                else:
                    info, tiles, pictures = result
                    result = ({**info, "recovery_reason": reason}, tiles, pictures)
            return result


def ping_worker() -> int:
    """Ensure the worker is up and return its PID."""
    return int(_rpc({"op": "ping"})["pid"])


def draw_in_worker(
    bundle,
    *,
    sides=None,
    distances=None,
    parts=None,
    values=None,
    device="auto",
    wind_only=False,
    close_ups=True,
    clay=False,
):
    """Execute `sheets._draw_in_process` inside the isolated WebGPU worker process."""
    from greenware.bundle.read import Bundle

    wire_bundle = Bundle(Path("."), bundle.sidecar, bundle.levels, bundle.generation, skin=bundle.skin)
    return _draw({
        "op": "draw",
        "bundle": wire_bundle,
        "sides": sides,
        "distances": distances,
        "parts": parts,
        "values": values,
        "device": device,
        "wind_only": wind_only,
        "close_ups": close_ups,
        "clay": clay,
    })


def draw_views_in_worker(bundle, *, level=0, device="auto", views):
    """Execute `pictures._draw_views_in_process` inside the isolated WebGPU worker process.

    The request is the bundle, the far level, the device and a list of resolved views in the GLB's frame; the
    answer holds one entry per view, with its own pixels and the device that drew it."""
    from greenware.bundle.read import Bundle

    wire_bundle = Bundle(Path("."), bundle.sidecar, bundle.levels, bundle.generation)
    return _draw({"op": "picture", "bundle": wire_bundle, "level": level, "device": device, "views": views})


def _serve() -> int:
    """Worker main loop: read framed requests from stdin, render via wgpu, write framed responses."""
    proto_in = sys.stdin.buffer
    proto_out = sys.stdout.buffer
    # Redirect stray print() calls to stderr so stdout carries only framed responses.
    sys.stdout = sys.stderr

    from greenware.view.sheets import _draw_in_process

    def cell(number):
        _write_frame(proto_out, pickle.dumps({"cell": number}))

    while True:
        raw = _read_frame(proto_in)
        if raw is None:
            return 0
        try:
            req = pickle.loads(raw)
            op = req.get("op")
            if op == "ping":
                resp: dict[str, Any] = {"ok": True, "pid": os.getpid()}
            elif op == "draw":
                result = _draw_in_process(
                    req["bundle"],
                    sides=req.get("sides"),
                    distances=req.get("distances"),
                    parts=req.get("parts"),
                    values=req.get("values"),
                    device=req.get("device", "auto"),
                    wind_only=bool(req.get("wind_only", False)),
                    close_ups=bool(req.get("close_ups", True)),
                    clay=bool(req.get("clay", False)),
                    cell=cell,
                )
                resp = {"ok": True, "result": result}
            elif op == "picture":
                from greenware.view.pictures import _draw_views_in_process

                result = _draw_views_in_process(
                    req["bundle"],
                    level=req.get("level", 0),
                    device=req.get("device", "auto"),
                    views=req["views"], cell=cell,
                )
                resp = {"ok": True, "result": result}
            else:
                resp = {
                    "ok": False,
                    "error": {"code": "BAD_ARGUMENT", "message": f"unknown worker op {op!r}", "next": "retry"},
                }
        except GreenwareError as exc:
            from greenware.errors import DeviceLost
            resp = {"ok": False, "device_lost": isinstance(exc, DeviceLost), "error": {"code": exc.code, "message": exc.message, "next": exc.next}}
        except Exception as exc:
            resp = {
                "ok": False,
                "error": {
                    "code": "VIEW_FAILED",
                    "message": f"WebGPU worker error: {type(exc).__name__}: {exc}",
                    "next": "check the graphics driver and retry the draw",
                },
            }
        _write_frame(proto_out, pickle.dumps(resp, protocol=pickle.HIGHEST_PROTOCOL))


if __name__ == "__main__":
    raise SystemExit(_serve())
