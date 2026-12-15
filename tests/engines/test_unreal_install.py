"""Unreal's importer works installed in a project, outside the checkout.

`greenware_unreal` loaded its helpers from `importers/shared`, which only the repository's harness puts on the
path. Here a new project holds the package `scripts/package_importers.py` writes, under `Content/Python`, where
Unreal finds it itself; the script runs from outside the checkout with nothing of the repository on the path."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from greenware.matrix.engines import engine_path
from greenware.matrix.run import UPROJECT
from greenware.ops.build import build

from engines.common import keep

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.unreal]


def test_the_package_imports_from_a_projects_content_python():
    away = Path(tempfile.mkdtemp(prefix="gw-unreal-install-"))
    packages = away / "packages"
    run = subprocess.run([sys.executable, str(ROOT / "scripts" / "package_importers.py"), "--out", str(packages),
                          "--no-npm"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert run.returncode == 0, run.stdout + run.stderr
    project = away / "Installed"
    shutil.copytree(packages / "greenware-unreal" / "greenware_unreal", project / "Content" / "Python" / "greenware_unreal")
    (project / "Installed.uproject").write_text(json.dumps(UPROJECT), encoding="utf-8")
    program = away / "programs" / "box.gw.py"
    program.parent.mkdir()
    shutil.copyfile(ROOT / "tests" / "programs" / "box.gw.py", program)
    bundle = str(Path(build(str(program), out=str(away / "out")).bundle).resolve())
    script, output, log = away / "unreal_install.py", away / "install.json", away / "install.log"
    shutil.copyfile(ROOT / "tests" / "engines" / "unreal_install.py", script)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    env["GREENWARE_INSTALL"] = json.dumps({"bundle": bundle, "output": str(output)})
    with log.open("w", encoding="utf-8") as stream:
        proc = subprocess.run([str(engine_path("unreal")), str(project / "Installed.uproject"),
                               f"-ExecutePythonScript={script}", "-RenderOffScreen", "-unattended", "-nop4",
                               "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"],
                              cwd=away, env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=900)
    assert output.exists(), f"editor exited {proc.returncode} without a receipt; see {log}"
    r = json.loads(output.read_text(encoding="utf-8"))
    assert r["error"] is None, r["error"]
    content = project / "Content" / "Python"
    for name, where in r["modules"].items():
        assert where and Path(where).resolve().is_relative_to(content.resolve()), (name, where)
    assert not [p for p in r["path"] if str(ROOT).lower() in p.lower()], r["path"]
    assert r["triangles"] == 12 and r["slots"] == {"wood": "MI_wood"}, r
    r.pop("path")
    r["modules"] = {k: Path(v).resolve().relative_to(project.resolve()).as_posix() for k, v in r["modules"].items()}
    keep("h3-packaging", {"unreal-install.json": r})
    shutil.rmtree(away, ignore_errors=True)
