"""The Blender add-on installs and imports from a fresh profile, outside the checkout.

In a clean Blender 5.2 profile, File > Import previously failed with
`ModuleNotFoundError: greenware_glb`: the repository's harness puts `importers/shared` on Python's path, and a
user's Blender does not. Here the zip `scripts/package_importers.py` writes is installed into a profile whose
config, scripts and extensions folders are temporary (never the user's own), from a folder outside the checkout,
with nothing of the repository on the path. File > Import runs through the registered operator; the file is saved,
and a second Blender process reopens it with the add-on still enabled and imports again."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from greenware.matrix.engines import engine_path
from greenware.ops.build import build

from engines.common import keep

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.blender]


def _blender(away: Path, profile: Path, name: str, *steps: str) -> dict:
    script = away / "blender_install.py"  # run from outside the checkout, so nothing of it is on the path
    shutil.copyfile(ROOT / "tests" / "engines" / "blender_install.py", script)
    out = away / f"{name}.json"
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    for var in ("CONFIG", "SCRIPTS", "EXTENSIONS", "DATAFILES"):
        # Blender uses one of these folders only when it exists. A folder that is named and not there sends it
        # back to the user's own profile: it then reads that profile's preferences and saves over them.
        (profile / var.lower()).mkdir(parents=True, exist_ok=True)
        env[f"BLENDER_USER_{var}"] = str(profile / var.lower())
    proc = subprocess.run([str(engine_path("blender")), "-b", "--python-exit-code", "1", "--python", str(script),
                           "--", str(out), *steps], cwd=away, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300)
    assert out.exists(), (name, proc.returncode, proc.stdout[-3000:], proc.stderr[-3000:])
    return json.loads(out.read_text(encoding="utf-8"))


def test_the_add_on_installs_imports_saves_and_reopens_from_a_fresh_profile():
    away = Path(tempfile.mkdtemp(prefix="gw-blender-install-"))
    profile, packages = away / "profile", away / "packages"
    run = subprocess.run([sys.executable, str(ROOT / "scripts" / "package_importers.py"), "--out", str(packages),
                          "--no-npm"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert run.returncode == 0, run.stdout + run.stderr
    program = away / "programs" / "box.gw.py"
    program.parent.mkdir()
    shutil.copyfile(ROOT / "tests" / "programs" / "box.gw.py", program)
    sidecar = next(Path(build(str(program), out=str(away / "out")).bundle).glob("*.gw.json"))
    blend = away / "box.blend"

    first = _blender(away, profile, "first", f"install:{packages / 'greenware-blender.zip'}", f"import:{sidecar}",
                     f"save:{blend}")
    assert first["error"] is None, first["error"]
    assert first["enabled"] and first["steps"] == ["install", "import", "save"], first
    assert (profile / "config" / "userpref.blend").is_file(), "the preferences were saved outside the test's profile"
    for name, where in first["modules"].items():
        assert where and Path(where).is_relative_to(profile), (name, where)  # the installed copy, not the checkout
    assert not [p for p in first["path"] if str(ROOT).lower() in p.lower()], first["path"]
    (box,) = first["meshes"]
    assert box["polygons"] == 12, box

    again = _blender(away, profile, "again", f"open:{blend}", f"import:{sidecar}")
    assert again["error"] is None and again["enabled"], again
    assert again["meshes"][0] == box and len(again["meshes"]) == 2, again["meshes"]  # reopened, then a second box
    record = {k: v for k, v in {"first": first, "again": again}.items()}
    for r in record.values():
        r.pop("path")
        r["modules"] = {k: Path(v).relative_to(profile).as_posix() for k, v in r["modules"].items()}
    keep("h3-packaging", {"blender-install.json": record})
    shutil.rmtree(away, ignore_errors=True)
