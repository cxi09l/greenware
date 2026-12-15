"""Warm editors for Greenware's own engine test stage: keep an editor open between bundles instead of a cold start
per test.

Opt-in only. GREENWARE_WARM_EDITORS must hold this process's id: scripts/check_engines.py sets it for the pytest it
runs in-process, unless it is already "0". `greenware matrix`, every user and the CLI children of a test see another
process id and stay cold. A test that is about cold starts opts out with the `cold_editors` mark, and any caller can
with `cold_editors()`. A replaced importer (GREENWARE_IMPORTERS) always runs cold.

A warm attempt only ever returns a success. Any failure (the job's own error, an importer error, a crash, a timeout,
an answer that does not check) retires its session, and matrix/run.py reruns the job cold, so every failure a test
normally sees comes from a cold run. If Chrome cannot stop, abort before retrying. Each session is keyed on what a cold launch would see:
the editor, the importer's files and the GREENWARE_ variables. A change of key closes the old session first.

Editors run a loop script that reads one JSON job per line on its standard input and writes each answer to the file
the job names. The end of that input, as when this process exits or dies, ends the editor. A session either serves
many jobs, reset between them, or one job each, the next editor started as soon as the last one answered (REUSE).
"""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import Future
from contextlib import contextmanager
from pathlib import Path

ENV = "GREENWARE_WARM_EDITORS"
REPORT_ENV = "GREENWARE_WARM_REPORT"  # optional: a JSON file for the summary written at exit
ENGINES_ENV = "GREENWARE_WARM_ENGINES"  # a comma list of engines to warm instead of QUALIFIED, for equivalence runs
ENGINES = ("blender", "three", "unreal")  # those with a warm runner (matrix/run.py WARM_RUNNERS)
# Those whose warm receipts matched cold ones in a live run: the engine stage warms only these unless told otherwise.
QUALIFIED: tuple[str, ...] = ("unreal",)
# Engines whose editor opens a shared scratch project (matrix/run.py projects_dir) that tests also launch on.
PROJECT_ENGINES = ("unreal", "unity")
# Whether one editor serves many jobs (True) or one job each, its successor started ahead of the next job (False).
# Blender names datablocks by a session counter (session_uid) in its receipts, which a reset does not rewind.
REUSE = {"blender": False, "three": True, "unreal": True}
POLL_S = 0.02
CLOSE_WAIT_S = 15.0


class WarmFailure(Exception):
    """A warm session could not finish a job; the caller reruns the job cold."""


_lock = threading.RLock()
_sessions: dict[str, "EditorSession | BrowserSession"] = {}
_spent: list["EditorSession"] = []
_cold: Counter = Counter()  # engine (or None for all) -> how many cold_editors() are open
stats: dict[str, Counter] = {}
_fallbacks: list[dict] = []


def _count(engine: str, what: str, n: int = 1) -> None:
    with _lock:
        stats.setdefault(engine, Counter())[what] += n


def enabled() -> bool:
    return os.environ.get(ENV) == str(os.getpid()) and not _cold[None]


def active() -> set[str]:
    asked = os.environ.get(ENGINES_ENV)
    return set(ENGINES) & (set(asked.split(",")) if asked is not None else set(QUALIFIED))


def wanted(engine: str) -> bool:
    """Whether this job should try a warm editor first."""
    if not enabled() or _cold[engine] or engine not in active() or "GREENWARE_IMPORTERS" in os.environ:
        return False
    # A caller with engine projects of its own (tests that also launch editors on them) runs cold.
    return engine not in PROJECT_ENGINES or "GREENWARE_ENGINE_PROJECTS" not in os.environ


@contextmanager
def cold_editors(engines: tuple[str, ...] | None = None):
    """Run engine jobs inside as cold starts, as `greenware matrix` does: every engine's, or only those named."""
    keys = list(engines) if engines is not None else [None]
    with _lock:
        park(tuple(e for e in PROJECT_ENGINES if engines is None or e in engines))
        _cold.update(keys)
    try:
        yield
    finally:
        with _lock:
            _cold.subtract(keys)


def park(engines: tuple[str, ...]) -> None:
    """Close these engines' editors, so a caller can open their projects itself."""
    with _lock:
        for engine in engines:
            _replace(engine, "parked")


def environment() -> tuple:
    """The part of the environment a cold launch would pass on that can change an editor's answer."""
    return tuple(sorted((k, v) for k, v in os.environ.items()
                        if k.startswith(("GREENWARE_", "PYTHON")) and k not in (ENV, REPORT_ENV)))


def fingerprint(*folders: Path) -> str:
    """Every file under the folders, by path, size and modification time: an edited importer gets a fresh editor."""
    digest = hashlib.sha256()
    for folder in folders:
        for top, dirs, files in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for name in sorted(files):
                path = os.path.join(top, name)
                info = os.stat(path)
                digest.update(f"{path}\0{info.st_size}\0{info.st_mtime_ns}\n".encode())
    return digest.hexdigest()


def _timeout(engine: str) -> float:
    from greenware.matrix.run import TIMEOUTS

    return TIMEOUTS[engine]  # read per job: a test may lower it for its own jobs


class EditorSession:
    """One editor running a loop script, its standard output and error in a log file that each job's log is cut from.

    `command(folder)` gives the editor's command line, or the command line and variables to add for the editor. Jobs
    reach it on its standard input (channel "stdin"), or as job-<n>.json files in the session folder (channel
    "files", for an editor whose scripts cannot read that input: it stops at a `stop` file or when the process
    named in GREENWARE_WARM_OWNER ends)."""

    def __init__(self, engine: str, key: tuple, command, env: dict[str, str], channel: str = "stdin",
                 watch: tuple[Path, ...] = ()) -> None:
        self.engine, self.key, self.jobs, self.channel, self.watch = engine, key, 0, channel, watch
        self.folder = Path(tempfile.mkdtemp(prefix=f"greenware-warm-{engine}-"))
        self.log_path = self.folder / "editor.log"
        self.ready: dict | None = None
        self.after: str | None = None  # the watched folders' fingerprint after the last job
        self._busy = threading.Lock()
        made = command(self.folder)
        cmd, extra = made if isinstance(made, tuple) else (made, {})
        env = {**env, **extra, "GREENWARE_WARM_OWNER": str(os.getpid())}
        with open(self.log_path, "wb") as log:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE if channel == "stdin" else subprocess.DEVNULL,
                                         stdout=log, stderr=subprocess.STDOUT, cwd=self.folder, env=env)
        _count(engine, "launches")

    def changed(self) -> bool:
        """Whether something other than this editor changed its watched folders since its last job."""
        return bool(self.watch) and self.after is not None and fingerprint(*self.watch) != self.after

    @property
    def pid(self) -> int:
        return int((self.ready or {}).get("pid", self.proc.pid))

    def alive(self) -> bool:
        return self.proc.poll() is None

    def _wait(self, path: Path, timeout: float, what: str) -> dict:
        until = time.monotonic() + timeout
        while True:
            if path.is_file():
                try:
                    return json.loads(path.read_text(encoding="utf-8"))
                except ValueError as error:
                    raise WarmFailure(f"{self.engine} wrote an unreadable answer to {what}: {error}") from error
                except PermissionError:  # Windows: a scanner can hold a new file for a moment
                    pass
            code = self.proc.poll()
            if code is not None:
                raise WarmFailure(f"{self.engine} exited {code} during {what}")
            if time.monotonic() > until:
                self.kill()
                raise WarmFailure(f"{self.engine} took longer than {timeout:g} s for {what}")
            time.sleep(POLL_S)

    def _log_from(self, start: int) -> str:
        try:
            with open(self.log_path, "rb") as log:
                log.seek(start)
                return log.read().decode("utf-8", errors="replace")
        except OSError as error:
            return f"(the session log could not be read: {error})"

    def job(self, payload: dict, label: str, runner) -> dict:
        """Run one job; its slice of the editor's log goes into `runner`'s log either way. Raises WarmFailure."""
        with self._busy:  # one job at a time, whichever thread asks
            return self._job(payload, label, runner)

    def _job(self, payload: dict, label: str, runner) -> dict:
        timeout = _timeout(self.engine)
        self.jobs += 1
        n = self.jobs
        answer = self.folder / f"answer-{n}.json"
        start = self.log_path.stat().st_size if self.ready is not None else 0  # the first job's log has the start
        line = json.dumps({**payload, "id": n, "answer": str(answer)})
        try:
            if self.ready is None:
                self.ready = self._wait(self.folder / "ready.json", timeout, "start")
            if self.channel == "stdin":
                self.proc.stdin.write((line + "\n").encode("utf-8"))
                self.proc.stdin.flush()
            else:
                part = self.folder / f"job-{n}.json.part"
                part.write_text(line, encoding="utf-8")
                for wait in (0.05, 0.2, 0.5, 1.0, 0):  # Windows: a scanner can hold a new file for a moment
                    try:
                        os.replace(part, self.folder / f"job-{n}.json")
                        break
                    except PermissionError:
                        if not wait:
                            raise
                        time.sleep(wait)
            reply = self._wait(answer, timeout, f"job {n}")
        except OSError as error:
            raise WarmFailure(f"{self.engine} stopped taking jobs: {error}") from error
        finally:
            runner.logs.append(f"=== {label}: warm {self.engine} session {self.pid}, job {n} ===\n{self._log_from(start)}")
            runner.flush()
        if reply.get("id") != n or reply.get("ok") is not True:
            raise WarmFailure(f"{self.engine} job {n} failed: {reply.get('error')}")
        if self.watch:
            self.after = fingerprint(*self.watch)
        return reply

    def finish(self) -> None:
        """No more jobs: the editor exits by itself once its input ends."""
        if self.channel == "stdin":
            try:
                self.proc.stdin.close()
            except OSError:
                pass
        else:
            try:
                (self.folder / "stop").write_text("stop", encoding="utf-8")
            except OSError:
                pass

    def close(self, wait: float = CLOSE_WAIT_S) -> None:
        self.finish()
        try:
            self.proc.wait(wait)
        except subprocess.TimeoutExpired:
            self.kill()
        shutil.rmtree(self.folder, ignore_errors=True)

    def kill(self) -> None:
        self.finish()
        if self.proc.poll() is None:
            self.proc.kill()
            try:
                self.proc.wait(30)
            except subprocess.TimeoutExpired:
                pass


class BrowserSession:
    """One Chrome under Playwright, on a thread of its own that takes jobs from a queue: Playwright's sync objects
    belong to the thread that made them, and the SDK, CLI and MCP routes call from different threads."""

    def __init__(self, key: tuple, chrome: Path, headed: bool) -> None:
        self.engine, self.key, self.jobs = "three", key, 0
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._ready: Future = Future()
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._serve, args=(chrome, headed), name="greenware-warm-three",
                                        daemon=True)
        self._thread.start()
        _count("three", "launches")

    def _serve(self, chrome: Path, headed: bool) -> None:
        from greenware.matrix.three import LAUNCH_ARGS, _playwright

        try:
            with _playwright()() as p:
                browser = p.chromium.launch(executable_path=str(chrome), headless=not headed, args=LAUNCH_ARGS)
                self._ready.set_result(browser.version)
                while True:
                    item = self._queue.get()
                    if item is None:
                        break
                    work, future = item
                    if not future.set_running_or_notify_cancel():
                        continue
                    try:
                        future.set_result(work(browser))
                    except BaseException as error:  # handed to the caller, who reruns the job cold
                        future.set_exception(error)
                    if not browser.is_connected():
                        break
                browser.close()
        except BaseException as error:
            if not self._ready.done():
                self._ready.set_exception(error)
        finally:
            self._done.set()
            while True:
                try:
                    item = self._queue.get_nowait()
                except queue.Empty:
                    break
                if item is not None and not item[1].done():
                    item[1].set_exception(WarmFailure("the warm browser closed"))

    def alive(self) -> bool:
        return not self._done.is_set()

    def call(self, work, log: list[str]):
        """`work(browser)` on the session's thread. Raises WarmFailure, or whatever `work` raised."""
        timeout = _timeout("three")
        try:
            self._ready.result(timeout)
        except Exception as error:
            raise WarmFailure(f"the warm browser did not start: {type(error).__name__}: {error}") from error
        if not self.alive():
            raise WarmFailure("the warm browser has closed")
        self.jobs += 1
        log.append(f"warm Chrome session, job {self.jobs}")
        future: Future = Future()
        self._queue.put((work, future))
        try:
            return future.result(timeout)
        except TimeoutError as error:
            future.cancel()
            raise WarmFailure(f"the warm browser took longer than {timeout:g} s") from error

    def close(self, wait: float = CLOSE_WAIT_S) -> None:
        self._queue.put(None)
        self._thread.join(wait)
        if self._thread.is_alive():
            # An in-flight Playwright call owns the output folder until it returns.
            # Never start a cold retry alongside it or discard the folder under it.
            raise SystemExit("Warm Chrome did not stop. Aborting the engine run before any retry.")

    kill = close  # Playwright's driver ends the browser when this process ends


_GRACEFUL = ("closed for a new key", "parked")


def _replace(engine: str, why: str) -> None:
    session = _sessions.pop(engine, None)
    if session is None:
        return
    _count(engine, why)
    if why in _GRACEFUL:  # waits: the next editor may open the same project
        session.close()
    else:
        session.kill()
        if isinstance(session, EditorSession):
            shutil.rmtree(session.folder, ignore_errors=True)


def editor(engine: str, key: tuple, command, env: dict[str, str] | None = None, channel: str = "stdin",
           watch: tuple[Path, ...] = ()) -> EditorSession:
    """The engine's live editor for `key`, started when there is none. `watch`: folders only this editor may change
    between its jobs, such as its project's content; any other change gets a fresh editor."""
    key = (*key, environment())
    with _lock:
        live = _sessions.get(engine)
        if live is not None and live.key != key:
            _replace(engine, "closed for a new key")
        elif live is not None and not live.alive():
            _replace(engine, "found exited")
        elif isinstance(live, EditorSession) and live.changed():
            _replace(engine, "closed after an outside change to its project")
        if engine not in _sessions:
            _sessions[engine] = EditorSession(engine, key, command, env or {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                                              channel, watch)
        return _sessions[engine]


def spent(engine: str, session: EditorSession, command, env: dict[str, str] | None = None) -> None:
    """After a job in a session that serves one job only: let it exit and start its successor now."""
    if REUSE.get(engine, True):
        return
    with _lock:
        if _sessions.get(engine) is session:
            del _sessions[engine]
        session.finish()
        _spent.append(session)
        _reap()
        _sessions[engine] = EditorSession(engine, session.key, command,
                                          env or {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                                          session.channel, session.watch)


def retire_after(engine: str, session, why: str) -> None:
    """The job passed, but this editor must not take another (for example it holds unsaved changes a cold editor
    would have dropped on exit)."""
    with _lock:
        if _sessions.get(engine) is session:
            _replace(engine, why)


def _reap() -> None:
    for session in list(_spent):
        if not session.alive():
            _spent.remove(session)
            shutil.rmtree(session.folder, ignore_errors=True)


def browser(chrome: Path) -> BrowserSession:
    headed = os.environ.get("GREENWARE_BROWSER_HEADED") == "1"
    key = (str(chrome), headed, environment())
    with _lock:
        live = _sessions.get("three")
        if live is not None and live.key != key:
            _replace("three", "closed for a new key")
        elif live is not None and not live.alive():
            _replace("three", "found exited")
        if "three" not in _sessions:
            _sessions["three"] = BrowserSession(key, chrome, headed)
        return _sessions["three"]


def passed(engine: str) -> None:
    _count(engine, "warm jobs")


def fallback(engine: str, error: BaseException) -> None:
    """A warm attempt failed: retire the engine's session; the caller reruns the job cold."""
    with _lock:
        _count(engine, "fallbacks")
        _fallbacks.append({"engine": engine, "error": f"{type(error).__name__}: {error}"[:2000]})
        _replace(engine, "retired after a failure")


def summary() -> dict:
    with _lock:
        return {"engines": {e: dict(c) for e, c in sorted(stats.items())}, "fallbacks": list(_fallbacks)}


def close_all() -> None:
    """Close every session, and say what the warm editors did, at most once per process."""
    with _lock:
        sessions = list(_sessions.values())
        _sessions.clear()
        spent_now = list(_spent)
        _spent.clear()
    for session in sessions:
        try:
            session.close()
        except Exception:
            pass
    for session in spent_now:
        try:
            session.close()
        except Exception:
            pass
    if not stats:
        return
    report = summary()
    lines = [f"warm editors: {engine}: " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
             for engine, counts in report["engines"].items()]
    lines += [f"warm fallback: {f['engine']}: {f['error'][:300]}" for f in report["fallbacks"]]
    print("\n".join(lines), file=sys.stderr, flush=True)
    where = os.environ.get(REPORT_ENV)
    if where:
        try:
            Path(where).write_text(json.dumps(report, indent=2), encoding="utf-8")
        except OSError:
            pass
    stats.clear()
    _fallbacks.clear()


atexit.register(close_all)
