"""Greenware's warm Blender for its own engine test stage (matrix/warm.py). Runs the importer's receipt.py once per
job, as a cold `blender -b --factory-startup --python receipt.py -- <bundle> <out>` would, after a factory reset
when it is not the editor's first job.

    blender -b --factory-startup --python-exit-code 1 --python warm_blender.py -- <receipt.py> <session folder>

Each job is a JSON line on standard input: {"id": n, "argv": [<bundle>, <out>], "answer": <file>}. The answer is
written to that file when the job is done. The end of the input, as when Greenware's process exits or dies, ends
Blender. It lives in the checkout beside check_engines.py: it ships in neither the wheel nor an importer.
"""
import json
import os
import runpy
import sys
import time
import traceback
from pathlib import Path

import bpy


def _answer(path: Path, data: dict) -> None:
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(data), encoding="utf-8")
    for wait in (0.05, 0.2, 0.5, 1.0, 2.0, 0):  # Windows: a scanner can hold a new file for a moment
        try:
            os.replace(part, path)
            return
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


def _flush() -> None:
    """Python's own streams, then the C library's, so this job's log is in the file before its answer."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass
    try:
        import ctypes

        (ctypes.CDLL("ucrtbase") if sys.platform == "win32" else ctypes.CDLL(None)).fflush(None)
    except Exception:
        pass


def _forget(folder: str) -> None:
    """Drop every module loaded from the importer's folder, so each job imports it afresh: receipt.py and its
    add-on keep state at module level."""
    for name, module in list(sys.modules.items()):
        where = getattr(module, "__file__", None)
        if where and os.path.normcase(os.path.abspath(where)).startswith(folder):
            del sys.modules[name]


def main() -> None:
    cut = sys.argv.index("--") + 1
    script, folder = Path(sys.argv[cut]).resolve(), Path(sys.argv[cut + 1])
    importer = os.path.normcase(str(script.parent)) + os.sep
    path0, argv0 = list(sys.path), sys.argv[:cut]
    _answer(folder / "ready.json", {"pid": os.getpid(), "version": bpy.app.version_string})
    first = True
    for line in sys.stdin:
        if not line.strip():
            continue
        job = json.loads(line)
        t0 = time.time()
        ok, error = True, None
        try:
            if not first:
                bpy.ops.wm.read_factory_settings(use_empty=False)
            first = False
            _forget(importer)
            sys.path[:] = path0
            sys.argv[:] = [*argv0, *job["argv"]]
            runpy.run_path(str(script), run_name="__main__")
        except SystemExit as stop:
            ok, error = stop.code in (None, 0), f"SystemExit({stop.code!r})"
        except BaseException:
            ok, error = False, traceback.format_exc()
            print(error, file=sys.stderr)
        _flush()
        _answer(Path(job["answer"]), {"id": job["id"], "ok": ok, "error": error, "seconds": round(time.time() - t0, 3)})


main()
