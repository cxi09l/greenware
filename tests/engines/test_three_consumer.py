"""greenware-three works in a clean consumer project outside the checkout.

The repository's three.js test loads the importer from the checkout, beside the repository's own node_modules.
Here `npm pack` makes the package a user would get, and a new project outside the checkout installs it beside
three.js. This install runs offline, at the version the lockfile already approves (30 November 2026);
nothing is downloaded or published. three.js is packed from the checkout's own install, which `npm ci` checked
against the lockfile: npm's cache alone could not name the version offline on the Linux test machine, which had the package's
bytes but not its registry listing. The consumer's page, in the installed Chrome, maps the bare
names to its own node_modules and loads a bundle with far levels through `loadBundle`. The local server serves
only the consumer's folder and the bundle, so nothing can come from the checkout."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from greenware.matrix.engines import engine_path
from greenware.matrix.three import serve
from greenware.ops.build import build

from engines.common import keep

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.three]


def _npm(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    npm = shutil.which("npm")
    assert npm, "npm is not on the path"
    return subprocess.run([npm, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=300)


def test_a_clean_consumer_loads_a_bundle_with_the_packed_importer():
    from playwright.sync_api import sync_playwright

    away = Path(tempfile.mkdtemp(prefix="gw-three-consumer-"))
    packages, consumer = away / "packages", away / "consumer"
    run = subprocess.run([sys.executable, str(ROOT / "scripts" / "package_importers.py"), "--out", str(packages)],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert run.returncode == 0, run.stdout + run.stderr
    (tarball,) = packages.glob("greenware-three-*.tgz")
    lock = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))
    version = lock["packages"]["node_modules/three"]["version"]
    consumer.mkdir()
    (consumer / "package.json").write_text(json.dumps({"name": "consumer", "private": True, "type": "module"}),
                                           encoding="utf-8")
    installed = json.loads((ROOT / "node_modules" / "three" / "package.json").read_text(encoding="utf-8"))
    assert installed["version"] == version, (installed["version"], version)
    packed = _npm("pack", str(ROOT / "node_modules" / "three"), "--pack-destination", str(packages),
                  "--ignore-scripts", cwd=away)
    assert packed.returncode == 0, packed.stdout + packed.stderr
    (three,) = packages.glob(f"three-{version}.tgz")
    install = _npm("install", "--offline", "--no-audit", "--no-fund", "--ignore-scripts", str(three), str(tarball),
                   cwd=consumer)
    assert install.returncode == 0, install.stdout + install.stderr
    shutil.copyfile(ROOT / "tests" / "engines" / "three_consumer.html", consumer / "index.html")
    program = away / "programs" / "potted.gw.py"
    program.parent.mkdir()
    shutil.copyfile(ROOT / "tests" / "programs" / "potted.gw.py", program)
    bundle = Path(build(str(program), out=str(away / "out")).bundle)
    sidecar = json.loads(next(bundle.glob("*.gw.json")).read_text(encoding="utf-8"))

    server, port = serve({"/consumer/": consumer, "/bundle/": bundle})
    asked, failed, errors = [], [], []
    try:
        with sync_playwright() as p:
            headed = os.environ.get("GREENWARE_BROWSER_HEADED") == "1"
            browser = p.chromium.launch(executable_path=str(engine_path("three")), headless=not headed)
            page = browser.new_page()
            page.on("request", lambda req: asked.append(req.url.split(f":{port}", 1)[1]))
            page.on("requestfailed", lambda req: failed.append(req.url))
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}/consumer/index.html?bundle=/bundle/&sidecar={sidecar['asset']}.gw.json")
            page.wait_for_function("window.__greenware !== undefined", timeout=60000)
            r = page.evaluate("window.__greenware")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    assert "error" not in r and not failed and not errors, (r, failed, errors)
    modules = [u for u in asked if u.endswith(".js")]
    assert "/consumer/node_modules/greenware-three/index.js" in modules, modules
    assert "/consumer/node_modules/three/build/three.module.js" in modules, modules
    assert all(u.startswith("/consumer/node_modules/") for u in modules), modules
    assert r["type"] == "LOD" and r["name"] == sidecar["asset"], r
    assert [lv["triangles"] for lv in r["levels"]] == [lv["triangles"] for lv in sidecar["levels"]], r["levels"]
    distances = [lv["distance"] for lv in r["levels"]]
    assert distances[0] == 0 and distances == sorted(distances) and len(set(distances)) == len(distances), distances
    record = {**r, "installed": {"three": three.name, "greenware-three": tarball.name}, "modules": sorted(set(modules))}
    keep("h3-packaging", {"three-consumer.json": record})
    shutil.rmtree(away, ignore_errors=True)
