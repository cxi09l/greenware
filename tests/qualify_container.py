"""Run a benign local check with a prepared Linux image. Keep the output for native engine imports."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import perf_counter
import uuid

from helpers import three_ways as routes

import greenware
from greenware.errors import GreenwareError
from greenware.ops import trust
from greenware.run import isolate

# This is the sender and recipient's shared fixture. Only the sender should ever see
# the host branch. This checks policy inside the worker without allocating large arrays,
# initiating a connection or trying to reach an actual host file or device.
PRELUDE = '''from pathlib import Path
from os import getpid, getuid, access, W_OK
if Path("/request/request.json").is_file():
    assert getuid() == 65534 and getpid() == 1
    assert not access(__file__, W_OK) and not access("/", W_OK)
    assert not Path("only-host").exists()
    assert not Path("/dev/dri").exists() and not Path("/dev/nvidia0").exists()
    assert not Path("/var/run/docker.sock").exists()
    import socket
    try:
        s = socket.socket()
    except PermissionError:
        pass
    else:
        s.close()
        raise RuntimeError("Socket creation should be denied")
    cg = Path("/sys/fs/cgroup")
    assert 0 < int((cg / "memory.max").read_text()) <= 1073741824
    assert 0 < int((cg / "pids.max").read_text()) <= 64
    quota, period = (cg / "cpu.max").read_text().split()
    assert 0 < int(quota) / int(period) <= 1.5
else:
    Path("only-host").write_text("sender")
'''


def bounded_wait(image, root):
    """A short sleep must be interrupted. Do not run an infinite loop or a memory stress test."""
    source = root / "pause"
    source.mkdir()
    entry = source / "wait.gw.py"
    entry.write_text("import time\ntime.sleep(6)\n", encoding="utf-8")
    inputs = root / "staged"
    isolate.stage(source, entry, {}, inputs)
    config = root / "client"
    config.mkdir()
    name = "greenware-" + uuid.uuid4().hex
    try:
        isolate._invoke(isolate.docker(config), isolate.arguments(name, inputs, image), name, seconds=2)
    except GreenwareError as error:
        assert error.code == "PROGRAM_TIMEOUT", error
    else:
        raise AssertionError("The deadline failed to stop the worker")


def verify(folder, dest):
    image = isolate.image_for(b"")
    fixture = (Path(__file__).resolve().parent / "programs" / "box.gw.py").read_text(encoding="utf-8")
    sender, reader = folder / "sender", folder / "reader"
    for path in (sender, reader):
        greenware.init(path=str(path))
    os.chdir(sender)
    owner = os.environ.get("GREENWARE_BUILT_LIST")
    os.environ["GREENWARE_BUILT_LIST"] = str(sender / "built.txt")
    current = greenware.build(program="programs/box.gw.py", text=PRELUDE + fixture)
    assert (sender / "programs/only-host").is_file()
    layout = greenware.build(program="programs/pair.scene.gw.py", text=PRELUDE + """
from greenware import Scene


def build(p):
    scene = Scene("pair")
    child = scene.asset("box.gw.py")
    scene.place(child, key="one")
    scene.place(child, key="two", at=(2, 0, 0))
    return scene
""")
    shutil.copytree(layout.bundle, reader / "pair")
    incoming = reader / "incoming"
    shutil.copytree(current.bundle, incoming)
    if owner is None:
        del os.environ["GREENWARE_BUILT_LIST"]
    else:
        os.environ["GREENWARE_BUILT_LIST"] = owner
    os.chdir(reader)
    trust._built.clear()
    assert not trust._built_here(current.source), "Use a fresh reader for the fixture"
    for api in (routes.sdk, routes.cli, routes.mcp):
        before = perf_counter()
        result = api("build", program="incoming/box.gw.py")
        assert "error" not in result, result
        bundle = Path(result["bundle"])
        recipe = json.loads((bundle / "box.recipe.json").read_bytes())
        assert recipe["mode"] == "docker-pinned" and recipe["author_runtime"]["image"] == image
        assert result["fingerprint"] == current.fingerprint
        assert not trust._built_here(current.source)
        check = api("check", bundle=str(bundle), require_same_recipe=True)
        assert check["ok"], check
        assert not trust._built_here(current.source)
        assert not list(reader.rglob("only-host"))
        print(api.__name__, f"{perf_counter()-before:.3f}s build and check", result["source"], image)
    bounded_wait(image, folder)
    # The child and the scene both contain the sentinel and must stay isolated.
    pair = greenware.build(program="pair/pair.scene.gw.py")
    assert pair.fingerprint == layout.fingerprint
    child_recipe = json.loads((Path(pair.bundle) / "assets/box/box.recipe.json").read_bytes())
    assert child_recipe["author_runtime"]["image"] == image
    assert greenware.check(bundle=pair.bundle).ok
    assert not trust._built_here(pair.source) and not trust._built_here(current.source)
    assert not list(reader.rglob("only-host"))
    print("Received scene and placed program verified", pair.fingerprint)
    shutil.copytree(bundle, dest)
    print("Verified all routes, host isolation and deadline. Saved", dest)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without optimization so the checks are enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Unused output folder for the asset bundle.")
    args = parser.parse_args()
    original = Path.cwd()
    with TemporaryDirectory() as temp:
        try:
            verify(Path(temp).resolve(), args.out.resolve())
        finally:
            os.chdir(original)
