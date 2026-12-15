"""M1-09: two matrix requests on one bundle queue on its lock; each caller keeps its own files (second review, N2).

The second request used to clear matrix/<engine>/ as soon as it took the lock, so the first caller, reading its
answer's paths a moment later, found the second request's picture or no file at all; MCP read its picture from the
path after the lock was freed. Now an engine writes into a folder of its request's own, each finished file is put
in place with one atomic replace, each answer carries its own files' SHA-256, and MCP sends the bytes taken under
the lock.

The reviewer's probe, on every route: a stand-in Blender (a real process, so the CLI runs it too) that writes a
picture of its own per call, the second call writing at once or after 2 s; and a stall between the first
request's return and its read of the files, until the second request is running (2 s) or done (at once)."""
from __future__ import annotations

import base64
import functools
import hashlib
import json
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

import greenware
from conftest import ROOT
from helpers.stand_in import blender_control, launcher
from helpers.three_ways import cli_args

STAND_IN = '''"""A stand-in Blender: copies the kept box receipt, reports the GLB files it read, draws a picture of its own."""
import hashlib, json, os, shutil, sys, time, uuid
from pathlib import Path
from PIL import Image, PngImagePlugin

bundle, out = Path(sys.argv[-2]), Path(sys.argv[-1])
marks = Path(os.environ["STAND_IN_MARKS"])
try:
    (marks / "first").mkdir()
    call = "first"
except FileExistsError:
    call = "second"
(marks / f"started-{call}").write_text(str(out))
if call == "second":
    time.sleep(float(os.environ["STAND_IN_DELAY"]))
receipt = json.loads(Path(os.environ["STAND_IN_KEPT"]).read_text(encoding="utf-8"))
for filename in receipt["sheet_views"].values():
    shutil.copyfile(Path(os.environ["STAND_IN_KEPT"]).parent / filename, out / filename)
(sidecar,) = bundle.glob("*.gw.json")
receipt["loaded"] = []
for level in json.loads(sidecar.read_bytes())["levels"]:
    data = (bundle / level["file"]).read_bytes()
    receipt["loaded"].append({"file": level["file"], "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
(out / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
info = PngImagePlugin.PngInfo()
info.add_text("call", f"{call} {uuid.uuid4()}")
Image.new("RGB", (8, 8), (200, 40, 40) if call == "first" else (40, 40, 200)).save(out / "picture.png", pnginfo=info)
(marks / f"done-{call}").write_text("")
'''


@pytest.fixture(params=[0.0, 2.0], ids=["second-writes-at-once", "second-writes-after-2s"])
def stand_in(request, workspace, monkeypatch):
    """A built box, and Blender replaced by the stand-in, for this process and the CLI's."""
    marks = workspace / "marks"
    marks.mkdir()
    script = workspace / "stand_in_blender.py"
    script.write_text(STAND_IN, encoding="utf-8")
    exe = launcher(workspace, script)
    monkeypatch.setenv("GREENWARE_BLENDER", str(exe))
    monkeypatch.setenv("STAND_IN_MARKS", str(marks))
    monkeypatch.setenv("STAND_IN_DELAY", str(request.param))
    monkeypatch.setenv("STAND_IN_KEPT", str(ROOT / "tests" / "fixtures" / "box_readbacks" / "blender" / "box.blender.receipt.json"))
    built = greenware.build("programs/box.gw.py")
    blender_control(workspace, built.bundle, monkeypatch)
    return SimpleNamespace(bundle=built.bundle, marks=marks, delay=request.param)


def _wait(path: Path, seconds: float = 60) -> None:
    end = time.time() + seconds
    while not path.exists():
        assert time.time() < end, f"{path.name} never appeared"
        time.sleep(0.02)


def _stall(s, second_done) -> None:
    """Hold the first caller after its request returned: till the second request's engine is running (it writes
    after 2 s), or till the second request has finished (it writes at once)."""
    if s.delay:
        _wait(s.marks / "started-second")
    else:
        second_done()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _check(s, first: dict, second: dict, read_after_stall: bytes) -> None:
    """Each answer passed and names its own picture; the file the first caller read is told apart by digest."""
    (a,), (b,) = first["engines"], second["engines"]
    assert first["ok"] and second["ok"], (first, second)
    assert a["files_sha256"]["picture"] != b["files_sha256"]["picture"], "the stand-in drew one picture per call"
    assert a["files_sha256"]["receipt"] and b["files_sha256"]["receipt"]
    # Read while the second request was still running, the file is the first's own; read after it finished, it is
    # the second's, and the first caller can tell, by the digest in its own answer.
    owner = a if s.delay else b
    assert _sha(read_after_stall) == owner["files_sha256"]["picture"]


def test_sdk_callers_on_one_bundle_each_keep_their_own_files(stand_in):
    s = stand_in
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(greenware.matrix, s.bundle, ["blender"])
        _wait(s.marks / "started-first")
        b = pool.submit(greenware.matrix, s.bundle, ["blender"])
        first = a.result(timeout=120)
        _stall(s, lambda: b.result(timeout=120))
        read = Path(first.engines[0].picture).read_bytes()  # never missing
        second = b.result(timeout=120)
    _check(s, first.model_dump(mode="json"), second.model_dump(mode="json"), read)


def test_cli_callers_on_one_bundle_each_keep_their_own_files(stand_in):
    s = stand_in
    args = cli_args("matrix", bundle=s.bundle, engines=["blender"])
    run = functools.partial(subprocess.Popen, args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            cwd=os.getcwd())
    a = run()
    _wait(s.marks / "started-first")
    b = run()
    out_a, err_a = a.communicate(timeout=120)
    assert a.returncode == 0, err_a[-2000:]
    first = json.loads(out_a.strip().splitlines()[-1])
    _stall(s, lambda: b.wait(timeout=120))
    read = Path(first["engines"][0]["picture"]).read_bytes()  # never missing
    out_b, err_b = b.communicate(timeout=120)
    assert b.returncode == 0, err_b[-2000:]
    _check(s, first, json.loads(out_b.strip().splitlines()[-1]), read)


def test_mcp_callers_on_one_bundle_each_get_their_own_picture(stand_in):
    """The tool function MCP registers, called from two threads, with the first held between the operation's return
    and the building of its images, where it used to read the picture's path."""
    from greenware.ops.mcp import _tool
    from greenware.ops.table import load_all

    s = stand_in
    op = load_all()["matrix"]
    second_done = threading.Event()

    @functools.wraps(op.fn)
    def held(**kw):
        result = op.fn(**kw)
        if threading.current_thread().name == "first":
            _stall(s, lambda: second_done.wait(120))
        return result

    tool = _tool(SimpleNamespace(fn=held, name=op.name, pictures=op.pictures))
    answers: dict[str, object] = {}

    def call(name):
        try:
            answers[name] = tool(bundle=s.bundle, engines=["blender"])
        except BaseException as e:  # noqa: BLE001 - kept, and reported below
            answers[name] = e
        finally:
            if name == "second":
                second_done.set()

    a = threading.Thread(target=call, args=("first",), name="first")
    a.start()
    _wait(s.marks / "started-first")
    b = threading.Thread(target=call, args=("second",), name="second")
    b.start()
    a.join(120)
    b.join(120)
    bodies, images = {}, {}
    for name, answer in answers.items():
        assert not isinstance(answer, BaseException), f"{name}: {answer!r}"
        text, *pictures = answer.content
        bodies[name] = json.loads(text.text)
        assert len(pictures) == 1, f"{name}: one engine, one picture"
        images[name] = base64.b64decode(pictures[0].data)
    first, second = bodies["first"], bodies["second"]
    assert first["ok"] and second["ok"], (first, second)
    for name, body in bodies.items():  # each caller's image is its own request's picture, by digest
        assert _sha(images[name]) == body["engines"][0]["files_sha256"]["picture"], name
    assert images["first"] != images["second"]
