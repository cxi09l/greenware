"""Warm editors of the engine test stage (src/greenware/matrix/warm.py), with stand-in editors: plain Python
processes that speak the same job protocol. CPU only: no editor, browser or drawing (the guard below)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from greenware.errors import GreenwareError
from greenware.matrix import run, warm

ROOT = Path(__file__).resolve().parents[1]


def _png() -> bytes:
    from io import BytesIO

    from PIL import Image

    data = BytesIO()
    Image.new("RGBA", (2, 2), (90, 120, 60, 255)).save(data, format="PNG")
    return data.getvalue()


PNG = _png()

# A stand-in editor: what receipt.py would write, from a module-level counter that a reset must not carry over.
EDITOR = textwrap.dedent('''
    import json, os, sys, time
    from pathlib import Path
    folder = Path(sys.argv[1])
    PNG = bytes.fromhex(sys.argv[2])
    def settle(act):  # Windows: a scanner can hold a new file for a moment
        for _ in range(50):
            try:
                return act()
            except PermissionError:
                time.sleep(0.05)
        return act()
    ready = folder / "ready.json.part"
    ready.write_text(json.dumps({"pid": os.getpid()}))
    settle(lambda: os.replace(ready, folder / "ready.json"))
    for line in sys.stdin:
        job = json.loads(line)
        bundle, out = job["argv"]
        out = Path(out)
        how = Path(bundle).name
        print(f"job {job['id']} of {bundle}", flush=True)
        if how == "crash":
            os._exit(3)
        if how == "hang":
            time.sleep(60)
        ok = how != "fail"
        if how == "error":
            (out / "error.txt").write_text("Traceback: planted")
        elif ok:
            (out / "picture.png").write_bytes(PNG)
            (out / "receipt.json").write_text(json.dumps({"picture": "picture.png", "bundle": how}))
        part = Path(job["answer"] + ".part")
        part.write_text(json.dumps({"id": job["id"], "ok": ok, "error": None if ok else "planted"}))
        settle(lambda: os.replace(part, job["answer"]))
''')


@pytest.fixture(autouse=True)
def guard(monkeypatch, tmp_path):
    """No real editor, browser or GPU: the engine locator and the GPU module are blocked."""
    monkeypatch.setitem(sys.modules, "wgpu", None)
    monkeypatch.setattr(run, "engine_path", lambda engine: tmp_path / f"no-{engine}.exe")
    monkeypatch.delenv(warm.ENV, raising=False)
    monkeypatch.delenv("GREENWARE_IMPORTERS", raising=False)
    yield
    warm.close_all()


@pytest.fixture
def stand_in(monkeypatch, tmp_path):
    """Blender's warm and cold runners replaced by the stand-in editor and a stand-in cold run."""
    script = tmp_path / "editor.py"
    script.write_text(EDITOR, encoding="utf-8")
    colds = []

    def command(folder):
        return [sys.executable, str(script), str(folder), PNG.hex()]

    def warm_runner(r, exe, bundle, root):
        session = warm.editor("blender", ("stand-in",), command)
        session.job({"argv": [str(bundle), str(r.out)]}, "import, receipt and picture", r)
        warm.spent("blender", session, command)

    def cold_runner(r, exe, bundle, root):
        colds.append(bundle.name)
        r.logs.append("=== import, receipt and picture: exit 0 ===\ncold")
        r.flush()
        (r.out / "picture.png").write_bytes(PNG)
        (r.out / "receipt.json").write_text(json.dumps({"picture": "picture.png", "bundle": bundle.name}))

    monkeypatch.setitem(warm.REUSE, "blender", True)
    monkeypatch.setitem(run.WARM_RUNNERS, "blender", warm_runner)
    monkeypatch.setitem(run.RUNNERS, "blender", cold_runner)
    return colds


def _bundle(tmp_path, name):
    folder = tmp_path / "bundles" / name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _on(monkeypatch):
    monkeypatch.setenv(warm.ENV, str(os.getpid()))
    monkeypatch.setenv(warm.ENGINES_ENV, ",".join(warm.ENGINES))


def test_only_the_process_named_in_the_variable_uses_warm_editors(monkeypatch):
    monkeypatch.delenv("GREENWARE_ENGINE_PROJECTS", raising=False)
    assert not warm.wanted("blender")
    _on(monkeypatch)
    monkeypatch.setenv(warm.ENV, "1")  # a child of the engine stage sees its parent's id, or a user's guess
    assert not warm.wanted("blender")
    _on(monkeypatch)
    assert warm.wanted("blender") and warm.wanted("three") and warm.wanted("unreal")
    assert not warm.wanted("godot")  # no warm runner
    with warm.cold_editors():
        assert not warm.wanted("blender")
    with warm.cold_editors(("unreal",)):
        assert warm.wanted("blender") and not warm.wanted("unreal")
    assert warm.wanted("unreal")
    monkeypatch.setenv("GREENWARE_ENGINE_PROJECTS", "elsewhere")  # a test's own engine projects: cold there
    assert warm.wanted("blender") and not warm.wanted("unreal")
    monkeypatch.setenv("GREENWARE_IMPORTERS", str(ROOT / "importers"))  # a planted importer runs cold
    assert not warm.wanted("blender")


def test_the_stage_warms_only_engines_that_qualified(monkeypatch):
    monkeypatch.setenv(warm.ENV, str(os.getpid()))
    monkeypatch.delenv(warm.ENGINES_ENV, raising=False)
    assert {e for e in warm.ENGINES if warm.wanted(e)} == set(warm.QUALIFIED)
    monkeypatch.setenv(warm.ENGINES_ENV, "three")
    assert [e for e in warm.ENGINES if warm.wanted(e)] == ["three"]


def test_a_child_process_of_the_engine_stage_stays_cold(monkeypatch):
    _on(monkeypatch)
    code = "from greenware.matrix import warm; print(warm.wanted('blender'))"
    shown = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, env=dict(os.environ))
    assert shown.stdout.strip() == "False"


def test_one_editor_serves_many_bundles_with_the_receipts_of_cold_runs(monkeypatch, tmp_path, stand_in):
    cold = {}
    for name in ("first", "second"):
        cold[name] = run.run_engine("blender", _bundle(tmp_path, name), tmp_path / "cold" / name)[0]
    assert stand_in == ["first", "second"]
    _on(monkeypatch)
    for name in ("first", "second", "first"):
        out = tmp_path / "warm" / name
        receipt, _ = run.run_engine("blender", _bundle(tmp_path, name), out)
        assert receipt == cold[name]
        log = (out / "log.txt").read_text(encoding="utf-8")
        assert "warm blender session" in log and f"of {_bundle(tmp_path, name)}" in log
        assert sorted(p.name for p in out.iterdir()) == ["log.txt", "picture.png", "receipt.json"]
    assert stand_in == ["first", "second"]  # no cold run while warm
    counts = warm.summary()["engines"]["blender"]
    assert counts == {"launches": 1, "warm jobs": 3}


@pytest.mark.parametrize("planted", ["fail", "crash", "error", "hang"])
def test_any_warm_failure_retires_the_editor_and_the_job_runs_cold(monkeypatch, tmp_path, stand_in, planted):
    _on(monkeypatch)
    run.run_engine("blender", _bundle(tmp_path, "ok"), tmp_path / "out" / "ok")
    monkeypatch.setitem(run.TIMEOUTS, "blender", 2)  # read for each job: a hang ends after 2 s
    out = tmp_path / "out" / planted
    started = time.monotonic()
    receipt, _ = run.run_engine("blender", _bundle(tmp_path, planted), out)
    assert time.monotonic() - started < 20
    assert receipt == {"picture": "picture.png", "bundle": planted}  # the cold run's
    assert stand_in == [planted]
    log = (out / "log.txt").read_text(encoding="utf-8")
    assert log.startswith("=== warm blender failed, so this job ran cold:") and log.endswith("cold")
    assert sorted(p.name for p in out.iterdir()) == ["log.txt", "picture.png", "receipt.json"]  # no error.txt
    run.run_engine("blender", _bundle(tmp_path, "again"), tmp_path / "out" / "again")
    counts = warm.summary()["engines"]["blender"]
    assert counts["fallbacks"] == 1 and counts["launches"] == 2 and counts["warm jobs"] == 2
    assert counts["retired after a failure"] == 1


def test_a_failure_the_cold_run_shares_is_reported_from_the_cold_run(monkeypatch, tmp_path, stand_in):
    _on(monkeypatch)

    def failing_cold(r, exe, bundle, root):
        r.logs.append("=== import, receipt and picture: exit 1 ===\ncold failure")
        r.flush()
        r.require_success(1, "import, receipt and picture")

    monkeypatch.setitem(run.RUNNERS, "blender", failing_cold)
    out = tmp_path / "out"
    with pytest.raises(GreenwareError) as caught:
        run.run_engine("blender", _bundle(tmp_path, "fail"), out)
    assert caught.value.code == "ENGINE_FAILED" and "exited 1" in str(caught.value)
    assert (out / "log.txt").read_text(encoding="utf-8").endswith("cold failure")
    assert not (out / "receipt.json").exists()


def test_a_cold_mark_or_context_starts_no_editor(monkeypatch, tmp_path, stand_in):
    _on(monkeypatch)
    with warm.cold_editors():
        run.run_engine("blender", _bundle(tmp_path, "one"), tmp_path / "out")
    assert stand_in == ["one"] and warm.summary()["engines"] == {}


@pytest.mark.cold_editors
def test_the_cold_editors_mark_keeps_a_test_cold(monkeypatch, tmp_path, stand_in):
    _on(monkeypatch)
    run.run_engine("blender", _bundle(tmp_path, "one"), tmp_path / "out")
    assert stand_in == ["one"]


def test_a_changed_environment_or_importer_gets_a_fresh_editor(monkeypatch, tmp_path, stand_in):
    _on(monkeypatch)
    run.run_engine("blender", _bundle(tmp_path, "one"), tmp_path / "out" / "1")
    monkeypatch.setenv("GREENWARE_SOMETHING", "else")
    run.run_engine("blender", _bundle(tmp_path, "one"), tmp_path / "out" / "2")
    counts = warm.summary()["engines"]["blender"]
    assert counts["launches"] == 2 and counts["closed for a new key"] == 1
    folder = tmp_path / "importer"
    folder.mkdir()
    (folder / "a.py").write_text("one")
    before = warm.fingerprint(folder)
    (folder / "a.py").write_text("two!")
    assert warm.fingerprint(folder) != before


def test_one_job_editors_start_the_next_one_ahead(monkeypatch, tmp_path, stand_in):
    _on(monkeypatch)
    monkeypatch.setitem(warm.REUSE, "blender", False)
    pids = []
    for name in ("one", "two", "three"):
        out = tmp_path / "out" / name
        run.run_engine("blender", _bundle(tmp_path, name), out)
        pids.append((out / "log.txt").read_text(encoding="utf-8").split("session ")[1].split(",")[0])
    assert len(set(pids)) == 3
    assert warm.summary()["engines"]["blender"] == {"launches": 4, "warm jobs": 3}  # the fourth waits


def _running(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            kernel.GetExitCodeProcess(handle, ctypes.byref(code))
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def test_an_editor_ends_when_the_process_that_owns_it_dies(tmp_path):
    script = tmp_path / "editor.py"
    script.write_text(EDITOR, encoding="utf-8")
    owner = textwrap.dedent(f'''
        import os, sys
        from greenware.matrix import warm
        session = warm.editor("blender", ("orphan",), lambda folder: [sys.executable, {str(script)!r}, str(folder),
                                                                       {PNG.hex()!r}])
        session.ready = session._wait(session.folder / "ready.json", 30, "start")
        print(session.pid, flush=True)
        os._exit(9)  # no atexit, no close: as if the engine stage were killed
    ''')
    done = subprocess.run([sys.executable, "-c", owner], capture_output=True, text=True, timeout=60)
    pid = int(done.stdout.strip())
    until = time.monotonic() + 15
    while _running(pid) and time.monotonic() < until:
        time.sleep(0.1)
    assert not _running(pid)


def test_closing_ends_every_editor_and_says_what_they_did(monkeypatch, tmp_path, stand_in, capsys):
    _on(monkeypatch)
    report = tmp_path / "warm.json"
    monkeypatch.setenv(warm.REPORT_ENV, str(report))
    run.run_engine("blender", _bundle(tmp_path, "one"), tmp_path / "out")
    (session,) = warm._sessions.values()
    warm.close_all()
    assert session.proc.poll() is not None and not session.folder.exists()
    assert "warm editors: blender: 1 launches, 1 warm jobs" in capsys.readouterr().err
    assert json.loads(report.read_text())["engines"] == {"blender": {"launches": 1, "warm jobs": 1}}


# The warm Blender's loop script, run by Python with a stand-in bpy module.
FAKE_BPY = textwrap.dedent('''
    import json, os
    resets = []
    class app:
        version_string = "stand-in"
    class _wm:
        @staticmethod
        def read_factory_settings(use_empty=False):
            resets.append(use_empty)
            with open(os.environ["RESETS"], "a") as f:
                f.write("reset\\n")
    class ops:
        wm = _wm
''')

RECEIPT = textwrap.dedent('''
    import json, sys
    from pathlib import Path
    from receipt_helper import SEEN  # a module of the importer's own, with state at module level
    SEEN.append(sys.argv[-2])
    STATE = {}
    def main(bundle, out):
        STATE[bundle] = True
        if Path(bundle).name == "broken":
            raise RuntimeError("planted")
        Path(out, "receipt.json").write_text(json.dumps({"seen": list(SEEN), "state": sorted(STATE)}))
    if __name__ == "__main__":
        main(*sys.argv[sys.argv.index("--") + 1:])
''')


def test_the_warm_blender_loop_reruns_receipt_py_afresh_after_a_factory_reset(tmp_path):
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "bpy.py").write_text(FAKE_BPY, encoding="utf-8")
    importer = tmp_path / "greenware-blender"
    importer.mkdir()
    (importer / "receipt.py").write_text("import sys\nfrom pathlib import Path\nsys.path[:0] = [str(Path(__file__)"
                                         ".resolve().parent)]\n" + RECEIPT, encoding="utf-8")
    (importer / "receipt_helper.py").write_text("SEEN = []\n", encoding="utf-8")
    session = tmp_path / "session"
    session.mkdir()
    loop = ROOT / "scripts" / "warm_blender.py"
    env = {**os.environ, "PYTHONPATH": str(fake), "RESETS": str(tmp_path / "resets.txt")}
    proc = subprocess.Popen([sys.executable, str(loop), "--", str(importer / "receipt.py"), str(session)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    jobs = []
    for i, name in enumerate(["a", "broken", "b"], 1):
        out = tmp_path / "out" / name
        out.mkdir(parents=True)
        jobs.append({"id": i, "argv": [str(tmp_path / name), str(out)], "answer": str(session / f"answer-{i}.json")})
    proc.stdin.write("".join(json.dumps(j) + "\n" for j in jobs).encode())
    proc.stdin.close()  # the end of the input ends the loop
    output = proc.communicate(timeout=60)[0].decode()
    assert proc.returncode == 0, output
    assert json.loads((session / "ready.json").read_text())["version"] == "stand-in"
    answers = [json.loads((session / f"answer-{i}.json").read_text()) for i in (1, 2, 3)]
    assert [a["ok"] for a in answers] == [True, False, True] and "planted" in answers[1]["error"]
    # Each job saw only itself: receipt.py and its helper were imported again, not reused.
    for name in ("a", "b"):
        receipt = json.loads((tmp_path / "out" / name / "receipt.json").read_text())
        assert receipt == {"seen": [str(tmp_path / name)], "state": [str(tmp_path / name)]}
    # The first job runs in the editor as it started; each later one after a factory reset.
    assert (tmp_path / "resets.txt").read_text().splitlines() == ["reset", "reset"]


def test_the_blender_runner_starts_the_loop_as_a_cold_blender_starts_receipt_py(monkeypatch, tmp_path):
    seen = {}

    class Session:
        def job(self, payload, label, r):
            seen["job"] = payload

    def editor(engine, key, command, env=None):
        seen["command"] = command(tmp_path / "session")
        return Session()

    monkeypatch.setattr(warm, "editor", editor)
    monkeypatch.setitem(warm.REUSE, "blender", True)
    root = ROOT / "importers"
    r = run.Runner("blender", tmp_path)
    run._blender_warm(r, Path("blender.exe"), tmp_path / "bundle", root)
    loop = str(ROOT / "scripts" / "warm_blender.py")
    script = str(root / "greenware-blender" / "receipt.py")
    assert seen["command"] == ["blender.exe", "-b", "--factory-startup", "--python-exit-code", "1", "--python", loop,
                               "--", script, str(tmp_path / "session")]
    assert seen["job"] == {"argv": [str(tmp_path / "bundle"), str(tmp_path)]}


# The warm Chrome, with a stand-in Playwright.
class _Page:
    def __init__(self, context):
        self.context = context


class _Context:
    def __init__(self, browser, viewport):
        self.browser, self.viewport, self.closed = browser, viewport, False

    def new_page(self):
        return _Page(self)

    def close(self):
        self.closed = True


class _Browser:
    version = "stand-in"

    def __init__(self, log):
        self.log = log

    def new_context(self, viewport):
        context = _Context(self, viewport)
        self.log.append(("context", threading.get_ident(), context))
        return context

    def is_connected(self):
        return True

    def close(self):
        self.log.append(("closed", threading.get_ident(), None))


def test_one_chrome_serves_jobs_from_any_thread_each_in_a_fresh_context(monkeypatch):
    from greenware.matrix import three

    log, launches = [], []

    class Playwright:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        class chromium:
            @staticmethod
            def launch(executable_path, headless, args):
                launches.append((executable_path, headless, args, threading.get_ident()))
                return _Browser(log)

    monkeypatch.setattr(three, "_playwright", lambda: Playwright)
    monkeypatch.setattr(three, "_pages", lambda page, **asked: (page.context, asked))
    session = warm.browser(Path("chrome.exe"))
    lines: list[str] = []
    first = session.call(lambda b: three._in_fresh_context(b, base="u"), lines)
    other = []
    worker = threading.Thread(target=lambda: other.append(session.call(
        lambda b: three._in_fresh_context(b, base="v"), lines)))
    worker.start()
    worker.join(30)
    second = other[0]
    assert len(launches) == 1 and launches[0][:3] == ("chrome.exe", True, three.LAUNCH_ARGS)
    assert launches[0][3] != threading.get_ident()  # the session's own thread
    (c1, a1), (c2, a2) = first, second
    assert c1 is not c2 and c1.closed and c2.closed and c1.viewport == three.VIEWPORT
    assert a1 == {"base": "u"} and a2 == {"base": "v"}
    assert {t for kind, t, _ in log if kind == "context"} == {launches[0][3]}
    assert lines == ["warm Chrome session, job 1", "warm Chrome session, job 2"]
    with pytest.raises(ZeroDivisionError):  # the job's own error reaches the caller, who reruns it cold
        session.call(lambda b: 1 / 0, lines)
    warm.close_all()
    assert not session.alive() and log[-1][0] == "closed"


# An editor whose scripts cannot read standard input takes job files, and stops at a stop file or with its owner.
FILE_EDITOR = textwrap.dedent('''
    import json, os, sys, time
    from pathlib import Path
    folder = Path(os.environ["GREENWARE_WARM_FOLDER"])
    owner = int(os.environ["GREENWARE_WARM_OWNER"])
    def settle(act):  # Windows: a scanner can hold a new file for a moment
        for _ in range(50):
            try:
                return act()
            except PermissionError:
                time.sleep(0.05)
        return act()
    project = Path(sys.argv[1])
    ready = folder / "ready.json.part"
    ready.write_text(json.dumps({"pid": os.getpid()}))
    settle(lambda: os.replace(ready, folder / "ready.json"))
    n = 0
    while True:
        job = folder / f"job-{n + 1}.json"
        if not job.is_file():
            if (folder / "stop").exists():
                break
            time.sleep(0.02)
            continue
        n += 1
        job = json.loads(settle(job.read_text))
        out = Path(job["args"]["out"])
        (out / "picture.png").write_bytes(bytes.fromhex(sys.argv[2]))
        (out / "receipt.json").write_text(json.dumps({"picture": "picture.png", "n": 1}))
        (project / "Content" / f"saved-{n}.uasset").write_text("asset")  # the job's own saves are its business
        unsaved = ["/Game/Leftover"] if Path(job["args"]["bundle"]).name == "unsaved" else []
        part = Path(job["answer"] + ".part")
        part.write_text(json.dumps({"id": job["id"], "ok": True, "unsaved": unsaved}))
        settle(lambda: os.replace(part, job["answer"]))
''')


@pytest.fixture
def file_editor(monkeypatch, tmp_path):
    script = tmp_path / "file_editor.py"
    script.write_text(FILE_EDITOR, encoding="utf-8")
    project = tmp_path / "project"
    (project / "Content").mkdir(parents=True)
    colds = []

    def command(folder):
        return [sys.executable, str(script), str(project), PNG.hex()], {"GREENWARE_WARM_FOLDER": str(folder)}

    def warm_runner(r, exe, bundle, root):
        session = warm.editor("unreal", ("stand-in",), command, channel="files", watch=(project / "Content",))
        reply = session.job({"args": {"bundle": str(bundle), "out": str(r.out)}}, "import, receipt and picture", r)
        if reply.get("unsaved"):
            warm.retire_after("unreal", session, "closed after unsaved content")

    def cold_runner(r, exe, bundle, root):
        colds.append(bundle.name)
        (r.out / "picture.png").write_bytes(PNG)
        (r.out / "receipt.json").write_text(json.dumps({"picture": "picture.png", "n": 1}))

    monkeypatch.setitem(run.WARM_RUNNERS, "unreal", warm_runner)
    monkeypatch.setitem(run.RUNNERS, "unreal", cold_runner)
    monkeypatch.delenv("GREENWARE_ENGINE_PROJECTS", raising=False)
    return project, colds


def test_a_file_fed_editor_serves_jobs_and_stops_at_its_stop_file(monkeypatch, tmp_path, file_editor):
    _on(monkeypatch)
    for name in ("one", "two"):
        run.run_engine("unreal", _bundle(tmp_path, name), tmp_path / "out" / name)
    assert file_editor[1] == []
    (session,) = warm._sessions.values()
    assert warm.summary()["engines"]["unreal"] == {"launches": 1, "warm jobs": 2}
    warm.close_all()
    assert session.proc.poll() == 0  # it left its loop by itself


def test_an_outside_change_to_the_project_or_unsaved_content_gets_a_fresh_editor(monkeypatch, tmp_path, file_editor):
    project, colds = file_editor
    _on(monkeypatch)
    run.run_engine("unreal", _bundle(tmp_path, "one"), tmp_path / "out" / "1")
    (project / "Content" / "Theirs.uasset").write_text("a test's own editor saved this")
    run.run_engine("unreal", _bundle(tmp_path, "two"), tmp_path / "out" / "2")
    run.run_engine("unreal", _bundle(tmp_path, "unsaved"), tmp_path / "out" / "3")
    run.run_engine("unreal", _bundle(tmp_path, "four"), tmp_path / "out" / "4")
    counts = warm.summary()["engines"]["unreal"]
    assert counts == {"launches": 3, "warm jobs": 4, "closed after an outside change to its project": 1,
                      "closed after unsaved content": 1}
    assert colds == []


def test_scene_bundles_never_reach_a_warm_unreal(monkeypatch, tmp_path, file_editor):
    _on(monkeypatch)
    scene = _bundle(tmp_path, "street")
    (scene / "street.scene.gw.json").write_text("{}")
    run.run_engine("unreal", scene, tmp_path / "out")
    assert file_editor[1] == ["street"] and warm.summary()["engines"] == {}


def test_parking_closes_project_editors_and_waits_for_them(monkeypatch, tmp_path, file_editor):
    _on(monkeypatch)
    run.run_engine("unreal", _bundle(tmp_path, "one"), tmp_path / "out")
    (session,) = warm._sessions.values()
    warm.park(warm.PROJECT_ENGINES)
    assert session.proc.poll() is not None and warm._sessions == {}
    assert warm.summary()["engines"]["unreal"]["parked"] == 1


def test_the_unreal_runner_starts_the_loop_as_a_cold_editor_starts_receipt_py(monkeypatch, tmp_path):
    seen = {}

    class Session:
        def job(self, payload, label, r):
            seen["job"] = payload
            return {"ok": True, "unsaved": ["/Engine/Transient"]}

    def editor(engine, key, command, env=None, channel="stdin", watch=()):
        seen["command"], seen["channel"], seen["watch"] = command(tmp_path / "session"), channel, watch
        return Session()

    monkeypatch.setattr(warm, "editor", editor)
    monkeypatch.setenv("GREENWARE_ENGINE_PROJECTS", str(tmp_path / "projects"))
    bundle = _bundle(tmp_path, "box")
    (bundle / "box.gw.json").write_text(json.dumps({"levels": []}))
    root = ROOT / "importers"
    run._unreal_warm(run.Runner("unreal", tmp_path), Path("UnrealEditor-Cmd.exe"), bundle, root)
    project = tmp_path / "projects" / "unreal-matrix"
    cmd, extra = seen["command"]
    assert cmd == ["UnrealEditor-Cmd.exe", str(project / "GreenwareMatrix.uproject"),
                   f"-ExecutePythonScript={ROOT / 'scripts' / 'warm_unreal.py'}", "-unattended",
                   "-nop4", "-nosplash", "-DisablePlugins=Fab", "-EnablePlugins=EditorToolset,PhysicsToolsets",
                   "-RenderOffScreen", "-stdout", "-FullStdOutLogOutput"]
    assert extra == {"GREENWARE_WARM_FOLDER": str(tmp_path / "session"),
                     "GREENWARE_WARM_SCRIPT": str(root / "greenware-unreal" / "receipt.py")}
    assert seen["channel"] == "files" and project / "Content" in seen["watch"]
    assert seen["job"] == {"args": {"bundle": str(bundle), "out": str(tmp_path)}}
