"""three.js: a local test page in the installed Chrome, driven by Playwright, served from a short-lived
local server. Two loads: through greenware-three (the receipt), and the level-0 GLB alone with plain
GLTFLoader (the plain-viewer check)."""
from __future__ import annotations

import base64
import json
import os
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from greenware.errors import GreenwareError
from greenware.matrix.engines import REPO

TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".html": "text/html", ".json": "application/json",
         ".glb": "model/gltf-binary", ".png": "image/png"}


class _Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, **TYPES}

    def __init__(self, *a, mounts: dict[str, Path], **kw):
        self.mounts = mounts
        super().__init__(*a, **kw)

    def translate_path(self, path: str) -> str:
        path = path.split("?", 1)[0].split("#", 1)[0]
        for prefix, folder in self.mounts.items():
            if path.startswith(prefix):
                target = (folder / path[len(prefix):]).resolve()
                if folder.resolve() in target.parents or target == folder.resolve():
                    return str(target)
        return str(Path("/nonexistent"))

    def log_message(self, *args):  # quiet
        pass


def serve(mounts: dict[str, Path]) -> tuple[ThreadingHTTPServer, int]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Handler, mounts=mounts))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


_CHUNK = 1 << 20


def _readback(page) -> dict:
    """Move JSON in bounded messages. A posed character can report millions of vertex coordinates.

    Playwright's per-value wire protocol can exhaust the tab before the first coordinate reaches
    Python. Retain one snapshot in the tab and slice it at UTF-16 character boundaries.
    """
    snapshot = page.evaluate_handle("""() => ({text: JSON.stringify(window.__greenware, (_, v) => {
        if (typeof v === "number" && !Number.isFinite(v)) throw new Error("Non-finite receipt value");
        return v === undefined ? null : v;
    })})""")
    try:
        pieces = []
        start = 0
        while True:
            part, start, done = snapshot.evaluate("""({text}, [start, size]) => {
                let end = Math.min(start + size, text.length);
                const last = text.charCodeAt(end - 1);
                if (last >= 0xD800 && last <= 0xDBFF) --end;
                return [text.slice(start, end), end, end === text.length];
            }""", [start, _CHUNK])
            pieces.append(part)
            if done:
                break
    finally:
        snapshot.dispose()
    text = "".join(pieces)
    del pieces
    return json.loads(text)


def _load(page, url: str, timeout_ms: int = 60000) -> dict:
    page.goto(url)
    page.wait_for_function("window.__greenware !== undefined", timeout=timeout_ms)
    result = _readback(page)
    if "error" in result:
        raise RuntimeError(result["error"])
    return result


def _png(data_url: str) -> bytes:
    return base64.b64decode(data_url.split(",", 1)[1])


def _playwright():
    """Playwright is an extra (`greenware[three]`), so a plain install lacks it until three.js is asked for."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise GreenwareError(
            "ENGINE_NOT_FOUND", "three.js is not set up on this machine: the playwright package is not installed",
            f'install it into the Python that runs Greenware: uv pip install --python "{sys.executable}" '
            '"playwright>=1.65". Without it, check and measure still verify the bundle; say in your delivery '
            'that three.js was not run') from e
    return sync_playwright


def run_three(chrome: Path, bundle: Path, out: Path, importers: Path, log: list[str]) -> None:
    sync_playwright = _playwright()

    (sidecar,) = bundle.glob("*.gw.json")
    side = json.loads(sidecar.read_text(encoding="utf-8"))
    level0 = side["glb"] if side.get("greenware") == "scene-sidecar-1" else side["levels"][0]["file"]
    from greenware.engine_resources import packaged_root
    modules = REPO / "node_modules"
    if ((REPO / "src/greenware/matrix/three.py").resolve() != Path(__file__).resolve()
            or not (modules / "three/build/three.module.js").is_file()):
        modules = packaged_root() / "node_modules"
    server, port = serve({"/repo/importers/": importers, "/repo/node_modules/": modules,
                          "/bundle/": bundle, "/out/": out})
    base = f"http://127.0.0.1:{port}/repo/importers/greenware-three/receipt.html?bundle=/bundle/"
    if side.get("compression") == "meshopt":
        base += "&decoder=meshopt"
    try:
        with sync_playwright() as p:
            # If headless Chrome cannot reach the GPU, run a headed browser on a
            # hidden display (GREENWARE_BROWSER_HEADED=1, under webgpu-run).
            headed = os.environ.get("GREENWARE_BROWSER_HEADED") == "1"
            browser = p.chromium.launch(executable_path=str(chrome), headless=not headed,
                                        args=["--use-angle=default", "--enable-gpu"])
            page = browser.new_page(viewport={"width": 512, "height": 512})
            page.on("console", lambda m: log.append(f"console {m.type}: {m.text}"))
            page.on("pageerror", lambda e: log.append(f"page error: {e}"))
            views = "&views=/out/sheet-views.json" if (out / "sheet-views.json").is_file() else ""
            imported = _load(page, f"{base}&sidecar={sidecar.name}{views}")
            plain = _load(page, f"{base}&plain={level0}")
            browser.close()
    finally:
        server.shutdown()
    (out / "picture.png").write_bytes(_png(imported["picture"]))
    (out / "plain.png").write_bytes(_png(plain["picture"]))
    receipt = imported["receipt"]
    if "sheet" in imported:  # the sheet's views (M2-08): null from an importer of M2-08 that was asked for none
        receipt["sheet_views"] = None
        receipt["sheet_light"] = imported.get("sheet_light")
        if imported["sheet"]:
            spec = imported["spec"]
            receipt["sheet_views"] = {}
            for name, url in imported["sheet"].items():
                (out / spec["file"].format(name)).write_bytes(_png(url))
                receipt["sheet_views"][name] = spec["file"].format(name)
            if imported.get("far"):  # each far level's picture (M1-13)
                receipt["far_pictures"] = {}
                for level, url in sorted(imported["far"].items(), key=lambda kv: int(kv[0])):
                    (out / spec["far"]["file"].format(level)).write_bytes(_png(url))
                    receipt["far_pictures"][str(level)] = spec["far"]["file"].format(level)
    receipt["plain"] = {**plain["receipt"], "picture": "plain.png"}
    with (out / "receipt.json").open("w", encoding="utf-8") as f:
        json.dump(receipt, f, separators=(",", ":"))
