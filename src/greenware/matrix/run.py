"""Run one engine headless on a bundle, and collect its receipt and picture."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import math
import re
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from greenware.bundle.storage import path_lock, relative_file
from greenware.errors import GreenwareError
from greenware.matrix.engines import REPO, engine_path, importers_root

TIMEOUTS = {"blender": 300, "godot": 300, "three": 300, "unreal": 1800, "unity": 1800}


class Runner:
    def __init__(self, engine: str, out: Path) -> None:
        self.engine = engine
        self.out = out
        self.logs: list[str] = []

    def run(self, cmd: list[str], label: str, cwd: Path | None = None,
            env: dict[str, str] | None = None) -> int:
        run_env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})}
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUTS[self.engine], cwd=cwd,
                                  env=run_env, errors="replace")
        except subprocess.TimeoutExpired as e:
            self.logs.append(f"=== {label}: timed out after {TIMEOUTS[self.engine]} s ===\n{e.stdout or ''}\n{e.stderr or ''}")
            self.flush()
            raise GreenwareError("ENGINE_TIMEOUT", f"{self.engine} ({label}) ran longer than {TIMEOUTS[self.engine]} s",
                                 f"read {self.engine}/log.txt in the matrix folder")
        self.logs.append(f"=== {label}: exit {proc.returncode} ===\n{proc.stdout}\n--- stderr ---\n{proc.stderr}")
        self.flush()
        return proc.returncode

    def flush(self) -> None:
        (self.out / "log.txt").write_text("\n".join(self.logs), encoding="utf-8")

    def require_success(self, status: int, stage: str) -> None:
        if status != 0:
            raise GreenwareError("ENGINE_FAILED", f"{self.engine} exited {status} during {stage}",
                                 f"read {self.engine}/log.txt in the matrix folder")


def _blender(r: Runner, exe: Path, bundle: Path, root: Path) -> None:
    script = root / "greenware-blender" / "receipt.py"
    stage = "import, receipt and picture"
    status = r.run([str(exe), "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(script),
                    "--", str(bundle), str(r.out)], stage)
    r.require_success(status, stage)


def _blender_warm(r: Runner, exe: Path, bundle: Path, root: Path) -> None:
    """The same receipt.py, run by the engine test stage's warm Blender (matrix/warm.py, scripts/warm_blender.py)."""
    from greenware.matrix import warm

    script = root / "greenware-blender" / "receipt.py"
    loop = REPO / "scripts" / "warm_blender.py"  # the checkout's: warm editors serve its own engine stage only

    def command(folder: Path) -> list[str]:
        return [str(exe), "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(loop),
                "--", str(script), str(folder)]

    importers = [script.parent] + [root / "shared"] * (root / "shared").is_dir()
    session = warm.editor("blender", (str(exe), str(script), warm.fingerprint(*importers)), command)
    session.job({"argv": [str(bundle), str(r.out)]}, "import, receipt and picture", r)
    warm.spent("blender", session, command)


def _godot(r: Runner, exe: Path, bundle: Path, root: Path) -> None:
    from PIL import Image

    project = r.out / "project"
    if project.exists():
        shutil.rmtree(project)
    shutil.copytree(root / "greenware-godot", project)
    (project / "project.godot").write_text(
        'config_version=5\n\n[application]\nconfig/name="greenware-matrix"\n\n'
        '[display]\nwindow/size/viewport_width=512\nwindow/size/viewport_height=512\n', encoding="utf-8")
    base = [str(exe), "--path", str(project)]
    advice = "read godot/log.txt in the matrix folder"
    status = r.run(base + ["--headless", "--script", "res://receipt.gd", "--", str(bundle), str(r.out)],
                   "headless receipt")
    r.require_success(status, "headless import")
    # Godot's headless mode has no renderer: the picture comes from a second run, its window off-screen.
    with tempfile.TemporaryDirectory(prefix="capture-", dir=r.out) as temp:
        capture = Path(temp)
        views = r.out / "sheet-views.json"
        if views.is_file():  # the sheet's views are drawn in the picture run (M2-08)
            shutil.copyfile(views, capture / views.name)
        status = r.run(base + ["--position", "-4000,-4000", "--resolution", "512x512", "--script", "res://receipt.gd",
                              "--", str(bundle), str(capture), "--picture"], "picture")
        r.require_success(status, "picture capture")
        pic = capture / "picture.png"
        receipt_path = r.out / "receipt.json"
        try:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            info = json.loads((capture / "picture.json").read_text(encoding="utf-8"))
            if not isinstance(receipt, dict):
                raise ValueError("expected a receipt object")
            if info["capture_id"] != capture.name or not info["renderer"]:
                raise ValueError("missing or mismatched capture identity")
            with Image.open(pic, formats=["PNG"]) as image:
                image.load()
        except (OSError, ValueError, KeyError, TypeError) as error:
            r.logs.append(f"Invalid Godot capture: {error}")
            r.flush()
            raise GreenwareError("ENGINE_FAILED", "Godot returned an incomplete picture or receipt", advice) from error
        pic.replace(r.out / "picture.png")
        receipt.update(picture="picture.png", renderer=info["renderer"])
        if "sheet_views" in info:  # an importer of M2-08 or later: the views it drew, null for none (M2-08)
            sheet = {}
            for name, file in (info["sheet_views"] or {}).items():
                if file in _SHEET and (capture / file).is_file():
                    (capture / file).replace(r.out / file)
                    sheet[name] = file
            receipt["sheet_views"] = sheet or None
            receipt["sheet_light"] = info.get("sheet_light") or None
            far = {}
            for level, file in (info.get("far_pictures") or {}).items():  # each far level's picture (M1-13)
                if _FAR.fullmatch(file) and (capture / file).is_file():
                    (capture / file).replace(r.out / file)
                    far[level] = file
            if far:
                receipt["far_pictures"] = far
        skin = capture / "skin.json"  # a skinned asset's poses: Godot bakes a skin only with a renderer (M0-20)
        if skin.is_file():
            try:
                receipt["skin"] = json.loads(skin.read_text(encoding="utf-8"))
            except ValueError as error:
                r.logs.append(f"Invalid Godot skin receipt: {error}")
        receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")


UPROJECT = {
    "FileVersion": 3,
    "EngineAssociation": "5.9",
    "Description": "Scratch project for Greenware's engine matrix.",
    "Plugins": [
        {"Name": "PythonScriptPlugin", "Enabled": True},
        {"Name": "EditorScriptingUtilities", "Enabled": True},
        {"Name": "GeometryScripting", "Enabled": True},
        # Store updates can target a newer editor build before it is installed.
        # Matrix projects use local files only.
        {"Name": "Fab", "Enabled": False},
    ],
}


def projects_dir() -> Path:
    """Scratch engine projects, kept warm between runs, outside the repository and any synced folder."""
    return Path(os.environ.get("GREENWARE_ENGINE_PROJECTS", Path.home() / ".greenware" / "engine-projects"))


def _unreal_matrix_project(bundle: Path) -> tuple[Path, bool]:
    (sidecar,) = bundle.glob("*.gw.json")
    data = json.loads(sidecar.read_bytes())
    if not data.get("skeleton"):
        return projects_dir() / "unreal-matrix", False
    # A new generator changes the source digest without changing the recipe fingerprint.
    # Keep earlier probe projects intact, including imports made with an older generator.
    from greenware.bundle.read import parse_glb

    doc, _ = parse_glb(relative_file(bundle, data["levels"][0]["file"]).read_bytes())
    generator = doc["asset"].get("generator", "")
    key = hashlib.sha256(generator.encode("utf-8")).hexdigest()[:12]
    return projects_dir() / f"unreal-matrix-probe-2-{key}", True


def _unreal_prepare(project: Path, exe: Path, rigged: bool) -> tuple[Path, list[str]]:
    """The asset matrix's own project, made when missing, under its engine-project lock."""
    (project / "Content").mkdir(parents=True, exist_ok=True)
    uproject = project / "GreenwareMatrix.uproject"
    if not uproject.is_file():
        uproject.write_text(json.dumps(UPROJECT, indent=2), encoding="utf-8")
    plugins = ["EditorToolset", "PhysicsToolsets"]
    if rigged:
        from greenware.unreal_probe import install

        alternate = os.getenv("GREENWARE_UNREAL_PROBE")
        install(uproject, exe, Path(alternate) if alternate else None)
        plugins.append("GreenwareSkinProbe")
    return uproject, plugins


def _unreal_warm(r: Runner, exe: Path, bundle: Path, root: Path) -> None:
    """The same receipt.py, run by the engine test stage's warm Unreal editor (matrix/warm.py, scripts/warm_unreal.py), on
    the asset matrix's own project. Scene bundles never come here: they need two cold opens (WARM_SUITS)."""
    from greenware.matrix import warm

    project, rigged = _unreal_matrix_project(bundle)
    script = root / "greenware-unreal" / "receipt.py"
    loop = REPO / "scripts" / "warm_unreal.py"
    with path_lock(project, "engine-project"):
        uproject, plugins = _unreal_prepare(project, exe, rigged)

        def command(folder: Path):
            return ([str(exe), str(uproject), f"-ExecutePythonScript={loop}", "-unattended", "-nop4", "-nosplash",
                     "-DisablePlugins=Fab", "-EnablePlugins=" + ",".join(plugins), "-RenderOffScreen", "-stdout",
                     "-FullStdOutLogOutput"], {"GREENWARE_WARM_FOLDER": str(folder), "GREENWARE_WARM_SCRIPT": str(script)})

        importers = [script.parent] + [root / "shared"] * (root / "shared").is_dir()
        # Only this editor may change its project between its jobs; anything else gets a fresh editor.
        watch = tuple(p for p in (project / "Content", project / "Config", project / "Plugins") if p.is_dir())
        session = warm.editor("unreal", (str(exe), str(uproject), tuple(plugins), str(script),
                                         warm.fingerprint(*importers)), command, channel="files", watch=watch)
        reply = session.job({"args": {"bundle": str(bundle), "out": str(r.out)}}, "import, receipt and picture", r)
    # A cold editor drops unsaved project content on exit; this one would carry it into the next job.
    dirty = reply.get("unsaved")
    if not isinstance(dirty, list) or any(str(name).startswith(("/Game/", "unknown:")) for name in dirty):
        r.logs.append(f"warm unreal: unsaved content after this job, so its editor closes: {dirty}")
        r.flush()
        warm.retire_after("unreal", session, "closed after unsaved content")


def _unreal(r: Runner, exe: Path, bundle: Path, root: Path) -> None:
    if any(bundle.glob("*.scene.gw.json")):
        # Scene receipts need two cold opens. A unique project allows a picture of the
        # reopened map without clearing or saving a user's current level.
        projects_dir().mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=projects_dir(), prefix="scene-") as scratch:
            project = Path(scratch)
            (project / "Content").mkdir()
            uproject = project / "GreenwareScene.uproject"
            uproject.write_text(json.dumps(UPROJECT), encoding="utf8")
            script = root / "greenware-unreal" / "receipt.py"
            for save, stage in [(True, "save instanced map"), (False, "reopen and compare instanced map")]:
                args = {"bundle": str(bundle), "out": str(r.out), "map": "/Game/Street", "save": save}
                code = r.run([str(exe), str(uproject), f"-ExecutePythonScript={script}", "-unattended", "-nop4",
                              "-nosplash", "-EnablePlugins=EditorToolset,PhysicsToolsets", "-RenderOffScreen",
                              "-stdout", "-FullStdOutLogOutput"], stage, env={"GREENWARE_UNREAL_ARGS": json.dumps(args)})
                r.require_success(code, stage)
                if (r.out / "error.txt").exists():
                    return
        return
    project, rigged = _unreal_matrix_project(bundle)
    with path_lock(project, "engine-project"):
        uproject, plugins = _unreal_prepare(project, exe, rigged)
        script = root / "greenware-unreal" / "receipt.py"
        extra_env = {"GREENWARE_UNREAL_ARGS": json.dumps({"bundle": str(bundle), "out": str(r.out)})}
        code = r.run([str(exe), str(uproject), f"-ExecutePythonScript={script}", "-unattended", "-nop4", "-nosplash",
                      # Existing warm projects predate the opt-out in UPROJECT.
                      "-DisablePlugins=Fab", "-EnablePlugins=" + ",".join(plugins),
                      "-RenderOffScreen", "-stdout", "-FullStdOutLogOutput"],
                     "import, receipt and picture", env=extra_env)
    r.require_success(code, "import, receipt and picture")


GLTFAST = "6.21.0"


def _unity_project(r: Runner, exe: Path, root: Path) -> Path:
    # Newer editors migrate Packages/manifest.json on open. Their built-in modules may
    # not exist in another installation. Keep the same family lock across all warm projects.
    # The normal locator verifies an executable on disk. A command supplied by
    # another runner can also be resolved at launch. Keep its namespace separate
    # and let that runner report the exit status of the launch itself.
    try:
        info = exe.stat()
    except FileNotFoundError:
        if exe.is_absolute() or exe.parent != Path("."):
            raise
        identity = ("command", os.path.normcase(str(exe)))
    else:
        identity = (os.path.normcase(str(exe.resolve())), info.st_size, info.st_mtime_ns)
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:16]
    project = projects_dir() / f"unity-matrix-{key}"
    if not (project / "ProjectSettings").is_dir():
        project.parent.mkdir(parents=True, exist_ok=True)
        stage = "create the scratch project"
        code = r.run([str(exe), "-batchmode", "-nographics", "-quit", "-createProject", str(project),
                      "-logFile", str(r.out / "unity-create.log")], stage)
        r.require_success(code, stage)
    manifest_path = project / "Packages" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    deps = manifest.setdefault("dependencies", {})
    want = {"com.unity.cloud.gltfast": GLTFAST,
            "com.instruktlabs.greenware": "file:" + (root / "greenware-unity").resolve().as_posix()}
    if any(deps.get(k) != v for k, v in want.items()):
        deps.update(want)
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return project


def _unity(r: Runner, exe: Path, bundle: Path, root: Path) -> None:
    project_path = projects_dir() / "unity-matrix"
    with path_lock(project_path, "engine-project"):
        project = _unity_project(r, exe, root)
        log = r.out / "unity.log"
        # No -quit: the editor keeps ticking while glTFast loads, and the method exits it when done.
        code = r.run([str(exe), "-batchmode", "-projectPath", str(project), "-executeMethod",
                      "Greenware.MatrixReceipt.Run", "-greenwareBundle", str(bundle), "-greenwareOut", str(r.out),
                      "-logFile", str(log)], "import, receipt and picture")
        if log.is_file():
            r.logs.append("=== unity.log ===\n" + log.read_text(encoding="utf-8", errors="replace"))
        r.logs.append(f"=== exit {code} ===")
        r.flush()
    r.require_success(code, "import, receipt and picture")


def _three(r: Runner, exe: Path, bundle: Path, root: Path, session=None) -> None:
    from greenware.matrix.three import run_three

    log: list[str] = []
    try:
        if session is None:
            run_three(exe, bundle, r.out, root, log)
        else:
            run_three(exe, bundle, r.out, root, log, session)
    except GreenwareError as e:  # already says what to do
        log.append(f"failed: {e}")
        raise
    except Exception as e:  # the page's own failure, kept in the log
        log.append(f"failed: {type(e).__name__}: {e}")
        raise GreenwareError("ENGINE_FAILED", "three.js failed during browser import or capture",
                             "read three/log.txt in the matrix folder") from e
    finally:
        r.logs.append("=== browser ===\n" + "\n".join(log))
        r.flush()


def _three_warm(r: Runner, exe: Path, bundle: Path, root: Path) -> None:
    """The same pages, in the engine test stage's warm Chrome (matrix/warm.py)."""
    from greenware.matrix import warm

    _three(r, exe, bundle, root, warm.browser(exe))


RUNNERS = {"blender": _blender, "godot": _godot, "unreal": _unreal, "unity": _unity, "three": _three}
# Only Greenware's own engine test stage uses these, and only when matrix/warm.py says so.
WARM_RUNNERS = {"blender": _blender_warm, "three": _three_warm, "unreal": _unreal_warm}
# Bundles a warm editor may take: Unreal's scene receipts need two cold opens, in two editor processes.
WARM_SUITS = {"unreal": lambda bundle: not any(bundle.glob("*.scene.gw.json"))}


def _check_picture(out: Path, filename: str, receipt: dict) -> None:
    from PIL import Image

    if not isinstance(receipt, dict) or receipt.get("picture") != filename:
        raise ValueError(f"the receipt must name {filename}")
    if (out / filename).is_symlink() or (out / filename).stat().st_nlink != 1:
        raise ValueError(f"the engine must supply its own {filename}")
    with Image.open(out / filename, formats=["PNG"]) as image:
        image.load()


def _finite_number(text: str) -> float:
    number = float(text)
    if not math.isfinite(number):
        raise ValueError("non-finite number in the native receipt")
    return number


_SHEET = tuple(f"sheet-{v}.png" for v in ("front", "right", "top"))  # the sheet's views (matrix/sheet.py, M2-08)
_RESULTS = ("receipt.json", "picture.png", "plain.png", *_SHEET, "unreal-scene-map.json")
_OUT_FILES = (*_RESULTS, "sheet-views.json", "log.txt", "error.txt")
_FAR = re.compile(r"far-[0-9]+\.png")  # each far level's picture (matrix/sheet.py FAR_FILE, M1-13): a result too


def _result(name: str) -> bool:
    return name in _RESULTS or _FAR.fullmatch(name) is not None


_SCRATCH_MARK = ".greenware-matrix-scratch"


def _remove_stale_runs(out: Path) -> None:
    """Only remove private directories left by this runner, under the output lock."""
    for work in out.glob(".run-*"):
        if not work.is_dir() or work.resolve() != work or work.is_symlink():
            continue
        mark = work / _SCRATCH_MARK
        if (mark.is_file() and not mark.is_symlink() and mark.stat().st_size == len(b"matrix run 1")
                and mark.read_bytes() == b"matrix run 1"):
            try:
                shutil.rmtree(work)
            except PermissionError:
                # A terminated editor may still have one file open. A later run can reclaim it.
                continue


def _file_in_use(destination: Path) -> GreenwareError:
    return GreenwareError("ENGINE_FAILED", f"could not replace the matrix file {destination.name}",
                          f"close any viewer holding {destination.name} open, check write access to "
                          "the matrix folder, then retry")


@contextmanager
def report_workspace(out: Path, *, panels=None):
    """Keep the comparable receipt and its pictures private until the complete report is ready."""
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with path_lock(out, "matrix-out"):
        _remove_stale_runs(out)
        # A stable path also reuses the native runner's path lock across repeated imports.
        work = out / ".run-report"
        try:
            work.mkdir()
        except FileExistsError:
            work = Path(tempfile.mkdtemp(dir=out, prefix=".run-"))
        (work / _SCRATCH_MARK).write_bytes(b"matrix run 1")
        try:
            yield work
        except (GreenwareError, OSError):
            publish(work, out, passed=False)
            raise
        else:
            publish(work, out, passed=True)
            if panels is not None:
                panels["complete"] = True
        finally:
            try:
                if panels is not None:
                    from greenware.matrix.sampling import publish_panels

                    publish_panels(work, out, panels["checks"] if panels.get("complete") else {})
            finally:
                shutil.rmtree(work, ignore_errors=True)


def publish(work: Path, out: Path, *, passed: bool) -> None:
    """Put each finished file of a run in `out` with one atomic replace each, so a reader finds a whole file from
    some run there, never a missing or half-written one while a run is going. A run that failed publishes only its
    diagnostics (log.txt, error.txt, an editor's log) and takes away the results of an earlier run, so its folder
    never shows an older picture as its own. Each answer gives the SHA-256 of its own files (ops/matrix.py)."""
    from greenware.bundle.storage import _replace

    made = set()
    destination = out
    try:
        for f in sorted(work.iterdir()):
            if not f.is_symlink() and f.is_file() and f.name != _SCRATCH_MARK and (passed or not _result(f.name)):
                destination = out / f.name
                _replace(f, destination)
                made.add(f.name)
        for stale in (*_OUT_FILES, *(f.name for f in out.glob("far-*.png") if _FAR.fullmatch(f.name))):
            if stale not in made:
                destination = out / stale
                destination.unlink(missing_ok=True)
    except PermissionError as exc:
        # Any unlocked results can be retired. The refused answer identifies the held file.
        for name in (*_RESULTS, *(f.name for f in out.glob("far-*.png") if _FAR.fullmatch(f.name))):
            try:
                (out / name).unlink(missing_ok=True)
            except PermissionError:
                continue
        raise _file_in_use(destination) from exc


def run_engine(engine: str, bundle: Path, out: Path) -> tuple[dict, float]:
    """Run one engine, serialized per output directory, and publish its files into `out`. The engine writes into a
    folder of this run's own inside `out`; its files are put in place only when it is done (publish)."""
    if engine not in RUNNERS:
        raise GreenwareError("ENGINE_NOT_READY", f"the {engine} importer is not built yet",
                             "choose engines that are ready")
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with path_lock(out, "matrix-out"):
        _remove_stale_runs(out)
        with tempfile.TemporaryDirectory(prefix=".run-", dir=out, ignore_cleanup_errors=True) as scratch:
            work = Path(scratch)
            (work / _SCRATCH_MARK).write_bytes(b"matrix run 1")
            try:
                receipt, seconds = _run_into(engine, bundle, work)
            except GreenwareError:
                publish(work, out, passed=False)
                raise
            publish(work, out, passed=True)
            return receipt, seconds


def _run_into(engine: str, bundle: Path, out: Path) -> tuple[dict, float]:
    """Run one engine into `out`, a folder of this run's own, and check what it wrote."""
    from greenware.matrix import warm

    t0 = time.time()
    # The sheet's camera and sun, in this engine's frame (M2-08): ops/matrix.py writes them beside this run's own
    # folder, from the bundle it holds open, and the engine finds them in its own.
    asked = out.parent / "sheet-views.json"
    if asked.is_file():
        shutil.copyfile(asked, out / asked.name)
    r = Runner(engine, out)
    if engine in WARM_RUNNERS and warm.wanted(engine) and WARM_SUITS.get(engine, bool)(bundle):
        receipt, note = _warm_into(engine, bundle, out)
        if receipt is not None:
            return receipt, time.time() - t0
        r.logs.append(note)
    return _checked_into(engine, RUNNERS[engine], bundle, out, r), time.time() - t0


def _warm_into(engine: str, bundle: Path, out: Path) -> tuple[dict | None, str]:
    """One try in the engine test stage's warm editor (matrix/warm.py), in a folder of its own inside this run's.
    Its files move up only when they pass every check a cold run's must. After any failure its session is retired,
    and the answer is None with a line for the cold run's log."""
    from greenware.matrix import warm

    attempt = out / ".warm"
    attempt.mkdir()
    asked = out / "sheet-views.json"
    if asked.is_file():
        shutil.copyfile(asked, attempt / asked.name)
    r = Runner(engine, attempt)
    try:
        receipt = _checked_into(engine, WARM_RUNNERS[engine], bundle, attempt, r)
    except Exception as error:  # whatever it was, the cold run decides
        warm.fallback(engine, error)
        tail = "\n".join(r.logs)[-1500:]
        shutil.rmtree(attempt, ignore_errors=True)
        return None, (f"=== warm {engine} failed, so this job ran cold: {type(error).__name__}: {error} ===\n"
                      f"{tail}\n=== end of the warm attempt ===")
    for f in attempt.iterdir():
        os.replace(f, out / f.name)
    attempt.rmdir()
    warm.passed(engine)
    return receipt, ""


def _checked_into(engine: str, runner, bundle: Path, out: Path, r: Runner) -> dict:
    from PIL.Image import DecompressionBombError

    advice = f"read {engine}/log.txt in the matrix folder"
    try:
        runner(r, engine_path(engine), bundle.resolve(), importers_root())
    except (OSError, ValueError, TypeError, LookupError, AttributeError, SyntaxError,
            RecursionError, DecompressionBombError) as error:
        r.logs.append(f"Engine setup or capture failed: {type(error).__name__}: {error}")
        r.flush()
        raise GreenwareError("ENGINE_FAILED", f"{engine} failed during setup or capture", advice) from error
    finally:
        # An editor can report a script exception in this file even when it exits zero.
        error_file = out / "error.txt"
        if error_file.is_file():
            r.logs.append("=== error.txt ===\n" + error_file.read_text(encoding="utf-8", errors="replace"))
            r.flush()
    if error_file.is_file():
        raise GreenwareError("ENGINE_FAILED", f"{engine} reported an importer error", advice)
    try:
        receipt = json.loads((out / "receipt.json").read_text(encoding="utf-8"),
                             parse_constant=_finite_number, parse_float=_finite_number)
        _check_picture(out, "picture.png", receipt)
        # Capture-only diagnostics have no asset. Every comparable asset receipt identifies its producer.
        if "asset" in receipt and (
            receipt.get("engine") != engine or receipt.get("receipt") != "receipt-1"
            or not isinstance(receipt.get("engine_version"), str) or not receipt["engine_version"].strip()
        ):
            raise ValueError("wrong or incomplete engine identity in the native receipt")
        if engine == "three":
            _check_picture(out, "plain.png", receipt.get("plain"))
    except (OSError, ValueError, SyntaxError, RecursionError, DecompressionBombError) as error:
        r.logs.append(f"Invalid native output: {error}")
        r.flush()
        raise GreenwareError("ENGINE_FAILED", f"{engine} returned an incomplete receipt or PNG", advice) from error
    return receipt
