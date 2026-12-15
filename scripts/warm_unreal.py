"""Greenware's warm Unreal editor for its own engine test stage (matrix/warm.py). Runs the importer's receipt.py once
per job, as a cold `UnrealEditor-Cmd <project> -ExecutePythonScript=receipt.py` would with GREENWARE_UNREAL_ARGS set.

    UnrealEditor-Cmd <project> -ExecutePythonScript=warm_unreal.py ...   (the cold run's other switches)

with GREENWARE_WARM_FOLDER (the session folder), GREENWARE_WARM_SCRIPT (receipt.py) and GREENWARE_WARM_OWNER (the
process that owns this editor) set. UnrealEditor-Cmd exits when this script returns, so it waits here between jobs.
Each job is a file job-<n>.json in the session folder: {"id": n, "args": {...}, "answer": <file>}. The answer is
written when the job is done, with the content packages left unsaved and the editor world's path. The script returns
at a `stop` file, or when the owning process has ended. It ships in neither the wheel nor an importer.
"""
import json
import os
import runpy
import sys
import time
import traceback
from pathlib import Path

import unreal

FOLDER = Path(os.environ["GREENWARE_WARM_FOLDER"])
SCRIPT = Path(os.environ["GREENWARE_WARM_SCRIPT"]).resolve()
OWNER = int(os.environ["GREENWARE_WARM_OWNER"])


def _owner():
    """A way to ask whether the owning process still runs, from a handle taken now: its id can be reused later."""
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x00100000, False, OWNER)  # SYNCHRONIZE
        if not handle:
            return lambda: False
        return lambda: kernel.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT: still running

    def running():
        try:
            os.kill(OWNER, 0)
        except OSError:
            return False
        return True

    return running


def _patiently(act):
    """Windows: a scanner can hold a new file for a moment."""
    for wait in (0.05, 0.2, 0.5, 1.0, 2.0, 0):
        try:
            return act()
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


def _answer(path: Path, data: dict) -> None:
    part = path.with_name(path.name + ".part")
    _patiently(lambda: part.write_text(json.dumps(data), encoding="utf-8"))
    _patiently(lambda: os.replace(part, path))


def _world() -> str:
    try:
        return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world().get_path_name()
    except Exception as error:
        return f"unknown: {type(error).__name__}: {error}"


def _unsaved() -> list:
    """The content packages a cold editor would drop unsaved on exit; a warm one would carry them to the next job."""
    try:
        return sorted(p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages())
    except Exception as error:
        return [f"unknown: {type(error).__name__}: {error}"]


def _forget(folder: str) -> None:
    """Drop every module loaded from the importer's folder, so each job imports receipt.py and its package afresh."""
    for name, module in list(sys.modules.items()):
        where = getattr(module, "__file__", None)
        if where and os.path.normcase(os.path.abspath(where)).startswith(folder):
            del sys.modules[name]


def main() -> None:
    running = _owner()
    importer = os.path.normcase(str(SCRIPT.parent)) + os.sep
    path0 = list(sys.path)
    _answer(FOLDER / "ready.json", {"pid": os.getpid(), "version": unreal.SystemLibrary.get_engine_version(),
                                    "world": _world(), "unsaved": _unsaved()})
    n = 0
    while True:
        job_file = FOLDER / f"job-{n + 1}.json"
        if not job_file.is_file():
            if (FOLDER / "stop").exists() or not running():
                return
            time.sleep(0.05)
            continue
        job = json.loads(_patiently(lambda: job_file.read_text(encoding="utf-8")))
        n += 1
        t0 = time.time()
        ok, error = True, None
        try:
            if n > 1:
                # A fresh preview world resets scene lighting and render state as a cold launch does.
                # This process only opens disposable asset-matrix projects, never a saved scene.
                if not unreal.EditorLoadingAndSavingUtils.new_blank_map(False):
                    raise RuntimeError("Unreal could not start a fresh preview world")
                unreal.SystemLibrary.collect_garbage()
            _forget(importer)
            sys.path[:] = path0
            os.environ["GREENWARE_UNREAL_ARGS"] = json.dumps(job["args"])
            runpy.run_path(str(SCRIPT), run_name="__main__")
        except SystemExit as stop:
            ok, error = stop.code in (None, 0), f"SystemExit({stop.code!r})"
        except BaseException:
            ok, error = False, traceback.format_exc()
            unreal.log_error(error)
        _answer(Path(job["answer"]), {"id": job["id"], "ok": ok, "error": error, "seconds": round(time.time() - t0, 3),
                                      "world": _world(), "unsaved": _unsaved()})


main()
